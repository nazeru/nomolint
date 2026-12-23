"""Capture the real services and reproduce the Trace Conformance experiment matrix."""
import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx

from nomolint.__main__ import write_json
from nomolint.conformance import EXITS, read_json
from observer.__main__ import capture


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("test_experiments", ROOT / "tests/integration/test_experiments.py")
BENCH = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = BENCH
SPEC.loader.exec_module(BENCH)

# name, variant, fault hook/type, restart, reject confirmation, observed final status
CASES = (
    ("v8-happy", "V8", None, None, False, "CONFIRMED"),
    ("v8-f1", "V8", ("order.inventory.send", "drop_request"), None, False, "CONFIRMED"),
    ("v8-f2", "V8", ("payment.charge.commit", "drop_response"), None, False, "CONFIRMED"),
    ("v8-f2-refund", "V8", ("payment.refund.commit", "drop_response"), None, True, "CANCELLED"),
    ("v8-f3-response", "V8", ("order.payment.response", "crash"), "order", True, "CANCELLED"),
    ("v8-f3-commit", "V8", ("order.create.commit.after_commit", "crash"), "order", False, "CONFIRMED"),
    ("v3-double-charge", "V3", ("payment.charge.commit", "drop_response"), None, False, "CONFIRMED"),
    ("v6-timeout", "V6", ("payment.charge.commit", "drop_response"), None, False, "CANCELLED"),
    ("v7-compensation", "V7", None, None, True, "CANCELLED"),
    ("v2-lost-work", "V2", ("order.inventory.send", "drop_request"), None, False, "PENDING"),
    ("v4-lost-work", "V4", ("order.create.between_order_and_outbox", "crash"), "order", False, "PENDING"),
)


def take_capture(out, name, variant, fault, restart, rejection, status):
    directory = out / name
    directory.mkdir(parents=True)
    bench = BENCH.Bench(directory, "01-happy")
    bench.scenario_path = (directory / "scenario.json").resolve()
    bench.scenario = {"scenario": name, "variant": variant, "faults": []}
    if fault:
        bench.scenario["faults"].append(dict(action=fault[0], type=fault[1], occurrence=1))
    write_json(bench.scenario_path, bench.scenario)
    request = {"sku": "book", "quantity": 2, "account_id": "alice", "amount": 1000,
               "reject_confirmation": rejection}
    manifest = {"capture_version": 1, "run_id": str(uuid4()), "kind": "real",
                "scenario": bench.scenario, "order_request": request, "restarts": []}
    with bench:
        bench.request("POST", "inventory", "/lab/stock", json={"sku": "book", "available": 10})
        bench.request("POST", "payment", "/lab/accounts", json={"account_id": "alice", "balance": 10000})
        manifest["initial_http"] = capture(bench.client, bench.urls)
        loses_creation = fault and fault[0].startswith("order.create.")
        try:
            response = bench.request("POST", "order", "/orders", json=request)
        except (httpx.RemoteProtocolError, httpx.ReadError) as error:
            assert loses_creation
            manifest["creation"] = {"disconnect": type(error).__name__}
        else:
            assert not loses_creation and response.status_code == 202
            manifest["creation"] = {"status": response.status_code, "body": response.json()}
        if restart:
            previous = bench.processes[restart]
            assert previous.wait(timeout=10) == 87
            bench.start(restart)
            bench.ready(restart)
            manifest["restarts"].append({"service": restart, "exit_code": previous.returncode,
                                         "old_pid": previous.pid, "new_pid": bench.processes[restart].pid})
        if status == "PENDING":
            action, kind = fault
            BENCH.eventually(lambda: bench.records("order", action, "fault_triggered"))
            if kind == "drop_request":
                BENCH.eventually(lambda: bench.records("order", "order.inventory.timeout", "result_unknown"))

        def stable_state():
            first = capture(bench.client, bench.urls)
            rows = first["order"]["orders"]
            if len(rows) != 1 or rows[0]["status"] != status:
                return None
            time.sleep(0.75 if status == "PENDING" else 0.15)
            return first if first == capture(bench.client, bench.urls) else None

        manifest["final_http"] = BENCH.eventually(stable_state)
    manifest.update(complete=True, quiescent=True)
    write_json(directory / "observations.json", manifest)


def control(captures, controls, source, name, edit):
    original = captures / source
    target = controls / name
    target.mkdir(parents=True)
    for file in original.glob("*.jsonl"):
        shutil.copyfile(file, target / file.name)
    manifest = read_json(original / "observations.json")
    manifest.update(kind="modified", parent_run=manifest["run_id"],
                    run_id=f"{manifest['run_id']}:{name}", mutation=name)
    edit(target, manifest)
    write_json(target / "observations.json", manifest)
    return target


def edit_payment(directory, mutate):
    path = directory / "payment.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    mutate(rows)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def changed_effect(directory, _):
    def mutate(rows):
        for row in rows:
            if row["action_id"] in {"payment.charge.commit", "payment.charge.effect"}:
                if "balance" in row["effects"]:
                    row["effects"]["balance"] -= 1
    edit_payment(directory, mutate)


def changed_order(directory, _):
    def mutate(rows):
        send = next(i for i, row in enumerate(rows) if row["event"] == "response_sending")
        receive = next(i for i, row in enumerate(rows) if row["event"] == "request_received")
        rows[send], rows[receive] = rows[receive], rows[send]
    edit_payment(directory, mutate)


def changed_correlation(directory, _):
    def mutate(rows):
        row = next(row for row in rows if row["event"] == "response_sending")
        row["response_id"] = str(uuid4())
    edit_payment(directory, mutate)


def uncertain_commit(directory, manifest):
    path = directory / "order.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    index = next(i for i, row in enumerate(rows) if row["action_id"] == "order.create.commit.after_commit")
    path.write_text("".join(json.dumps(row) + "\n" for row in rows[:index]), encoding="utf-8")
    manifest["quiescent"] = False
    manifest["complete"] = False


def matrix(out, captures, jar, java):
    controls = out / "controls"
    reports = out / "reports"
    real = (
        ("v8-happy", "V8NoFault", "passed"),
        ("v8-f1", "V8RequestLoss", "passed"),
        ("v8-f2", "V8ResponseLoss", "passed"),
        ("v8-f2-refund", "V8RefundLoss", "passed"),
        ("v8-f3-response", "V8ResponseCrash", "passed"),
        ("v8-f3-commit", "V8CreationCrash", "passed"),
        ("v3-double-charge", "V3ResponseLoss", "violated"),
        ("v6-timeout", "V6ResponseLoss", "violated"),
        ("v7-compensation", "V7Compensate", "violated"),
        ("v2-lost-work", "V2RequestLoss", "passed"),
        ("v4-lost-work", "V4CreationCrash", "passed"),
    )
    checks = [(name, captures / name, case, "CONFORMANT", business,
               ["--inputs-from-trace"] if name == "v8-f3-response" else []) for name, case, business in real]
    checks.append(("v3-vs-v8", captures / "v3-double-charge", "V8ResponseLoss", "INCONSISTENT", "violated",
                   ["--compare-variant"]))
    for name, source, case, mutate, expected in (
        ("changed-effect", "v8-happy", "V8NoFault", changed_effect, "INCONSISTENT"),
        ("changed-order", "v8-happy", "V8NoFault", changed_order, "INCONSISTENT"),
        ("changed-correlation", "v8-happy", "V8NoFault", changed_correlation, "INCONSISTENT"),
        ("missing-log", "v8-happy", "V8NoFault", lambda root, _: (root / "payment.jsonl").unlink(),
         "INCONCLUSIVE"),
        ("ambiguous-commit", "v8-f3-commit", "V8CreationCrash", uncertain_commit, "INCONCLUSIVE"),
        ("incompatible-version", "v8-happy", "V8NoFault", lambda _, manifest: manifest.update(capture_version=99),
         "INCONCLUSIVE"),
    ):
        checks.append((name, control(captures, controls, source, name, mutate), case, expected, None, []))
    for name, flags in (
        ("missing-map", ["--map", str(out / "missing.map.json")]),
        ("search-limit", ["--timeout", "0.2"]),
        ("observation-limit", ["--max-observations", "2"]),
        ("variant-mismatch", []),
    ):
        target = captures / ("v3-double-charge" if name == "variant-mismatch" else "v8-happy")
        case = "V8ResponseLoss" if name == "variant-mismatch" else "V8NoFault"
        checks.append((name, target, case, "INCONCLUSIVE", None, flags))
    summary = []
    for name, directory, case, expected, business, extra in checks:
        prefix = reports / name
        command = [sys.executable, "-m", "nomolint", "conformance", case, "--capture", str(directory),
                   "--out", str(prefix), *extra]
        if jar:
            command += ["--jar", str(jar)]
        if java:
            command += ["--java", java]
        start = time.monotonic()
        process = subprocess.run(command, cwd=ROOT, stdout=subprocess.DEVNULL, timeout=120)
        check = read_json(prefix.with_suffix(".json"))
        search = check["search"]
        actual = check["verdict"]
        observed_business = check["business"]["observed"]["status"]
        totals = {field: sum(run[field] for run in search["runs"])
                  if all(field in run for run in search["runs"]) else None for field in ("generated", "distinct")}
        row = {"experiment": name, "capture": directory.name, "case": case,
               "expected": expected, "actual": actual, "expectedBusiness": business,
               "observedBusiness": observed_business, "seconds": round(time.monotonic() - start, 3),
               "searchSeconds": search["seconds"], "searches": len(search["runs"]), **totals}
        summary.append(row)
        print(name, actual, observed_business, row["seconds"], row["distinct"], flush=True)
        assert process.returncode == EXITS[actual]
    write_json(out / "results.json", summary)
    failures = [row["experiment"] for row in summary if row["expected"] != row["actual"]
                or row["expectedBusiness"] not in (None, row["observedBusiness"])]
    assert not failures, failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--captures", type=Path, help="reuse captures from a previous experiment run")
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--java")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    captures = args.captures.resolve() if args.captures else out / "captures"
    if args.captures is None:
        for case in CASES:
            take_capture(captures, *case)
    matrix(out, captures, args.jar, args.java)


if __name__ == "__main__":
    main()
