"""Reuse the synthetic licensing model and the existing HTTP experiment harness."""

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

import httpx

from docs.conformance import experiments as bench
from nomolint.__main__ import read_inputs, write_json
from nomolint.compiler import compile_model
from nomolint.conformance import read_json
from nomolint.ir import CombinedPlan, CrashSite, FaultPlan, Progress, RequestSite
from nomolint.tlc import inspect_output
from observer.__main__ import capture
from observer.invariants import evaluate

from .run import HERE, MODEL, check, relative, save_program


def license_checks(out, java, jar):
    directory = out / "license"
    directory.mkdir()
    model, checks, suite = read_inputs(MODEL / "license/ir")
    results = {}
    program = compile_model(model, checks, suite.plans["AckLoss"], "GeneratedAckLoss")
    module = save_program(program, directory)
    for name, case in suite.cases.items():
        cfg = directory / f"{name}.cfg"
        cfg.write_text(program.config(suite.variants[case.variant]), encoding="utf-8")
        results[name] = {
            "safety": check(out, java, jar, module, cfg, keep_going=True),
            "search": check(out, java, jar, module, cfg, trace=directory / f"{name}.trace.json",
                            witness="Unreachable_" + case.witness if case.witness else None),
        }
    # The following declarations reproduce tests/integration/test_tlc_progress.py.
    model.sites["Request"] = RequestSite(
        kind="pre_delivery", action="RequestSeat", hook=model.actions["RequestSeat"].sources[0],
        pc="caller", exchange="pending", timeout="Timeout", suppressed="lost",
    )
    model.sites["Decision"] = CrashSite(
        kind="post_commit", action="AllocateSeat", hook=model.actions["AllocateSeat"].sources[0],
    )
    plan = CombinedPlan(rules=[FaultPlan(rule="F1", boundaries=["Request"], budget=1),
                               FaultPlan(rule="F3", boundaries=["Decision"], budget=1)])
    checks.progress = Progress(created=True, terminal=["=", "$business.access", "GRANTED"])
    checks.witnesses["Recovered"] = ["and", checks.progress.terminal,
                                     ["=", "$requestsLeft", 0], ["=", "$crashesLeft", 0]]
    name = "ReplayF1F3"
    program = compile_model(model, checks, plan, "GeneratedF1F3")
    module = save_program(program, directory)
    settings = suite.variants["Replay"]
    cfg = directory / f"{name}.cfg"
    cfg.write_text(program.config(settings, mode="safety"), encoding="utf-8")
    work, live = (directory / f"{name}.{mode}.cfg" for mode in ("work", "live"))
    for config, mode in ((work, "work"), (live, "live")):
        config.write_text(program.config(settings, mode=mode), encoding="utf-8")
    results[name] = {
        "safety": check(out, java, jar, module, cfg, keep_going=True),
        "work": check(out, java, jar, module, work),
        "live": check(out, java, jar, module, live),
        "search": check(out, java, jar, module, cfg, witness="Unreachable_Recovered",
                        trace=directory / f"{name}.trace.json"),
    }
    write_json(directory / "results.json", results)
    return results


def timing_probes(out, java, jar, rows):
    evidence = out / "timing"
    evidence.mkdir()
    results = {}
    for name in ("V8NoFault", "V8Combined"):
        result = rows[name]["safety"][0]
        module, cfg = (out / result[k] for k in ("module", "config"))
        with tempfile.TemporaryDirectory(prefix="nomolint-evaluation-") as temp:
            shutil.copyfile(module, f"{temp}/{module.name}")
            shutil.copyfile(cfg, f"{temp}/{cfg.name}")
            command = [java, "-Xmx512m", "-XX:+UseParallelGC", "-jar", str(jar), *result["args"]]
            start = time.perf_counter()
            with subprocess.Popen(command, cwd=temp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  encoding="utf-8", errors="replace") as proc:
                timer = threading.Timer(90, proc.kill)
                timer.start()
                try:
                    lines = [{"seconds": round(time.perf_counter() - start, 6), "line": line.rstrip()}
                             for line in proc.stdout]
                    code = proc.wait()
                finally:
                    timer.cancel()
            total = round(time.perf_counter() - start, 6)
        stages = {}
        for stage, prefix in (("banner", "TLC2"), ("searchBanner", "Running breadth-first"),
                              ("parsing", "Parsing file"), ("initialStates", "Computing initial states"),
                              ("completed", "Model checking completed"), ("finished", "Finished in")):
            stages[stage] = next((line["seconds"] for line in lines if line["line"].startswith(prefix)), None)
        log = evidence / f"{name}.json"
        for item in lines:
            if item["line"].startswith("Parsing file "):
                filename = item["line"].split(" (", 1)[0].removeprefix("Parsing file ")
                item["line"] = "Parsing file " + filename.replace("\\", "/").rsplit("/", 1)[-1]
        write_json(log, lines)
        results[name] = dict(stages, process=total, stdout=relative(out, log),
                             result=inspect_output("\n".join(line["line"] for line in lines), code))
    write_json(evidence / "results.json", results)
    return results


def summarize_capture(root, directory):
    manifest = read_json(directory / "observations.json")
    state = manifest["final_http"]
    faults = []
    for service in ("order", "inventory", "payment"):
        for line in (directory / f"{service}.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event["event"] == "fault_triggered":
                faults.append([event["action_id"], event["effects"]["type"], event["effects"]["occurrence"]])
    return {"status": state["order"]["orders"][0]["status"],
            "stock": state["inventory"]["stock"][0]["available"],
            "balance": state["payment"]["accounts"][0]["balance"],
            "charges": len(state["payment"]["charges"]), "refunds": len(state["payment"]["refunds"]),
            "violations": [item.invariant for item in evaluate(**state)],
            "faults": sorted(faults), "restarts": manifest["restarts"],
            "observations": relative(root, directory / "observations.json"),
            "logs": [relative(root, path) for path in sorted(directory.glob("*.jsonl"))]}


def capture_joint(out, case):
    directory = out / case["name"]
    directory.mkdir(parents=True)
    runtime = bench.BENCH.Bench(directory, "01-happy")
    runtime.scenario_path = directory / "scenario.json"
    runtime.scenario = {"scenario": case["name"], "variant": case["variant"],
                        "faults": [dict(action=a, type=k, occurrence=1) for a, k in case["faults"]]}
    write_json(runtime.scenario_path, runtime.scenario)
    request = {"sku": "book", "quantity": 2, "account_id": "alice", "amount": 1000,
               "reject_confirmation": False}
    with runtime:
        runtime.request("POST", "inventory", "/lab/stock", json={"sku": "book", "available": 10})
        runtime.request("POST", "payment", "/lab/accounts", json={"account_id": "alice", "balance": 10000})
        initial = capture(runtime.client, runtime.urls)
        try:
            runtime.request("POST", "order", "/orders", json=request)
        except (httpx.RemoteProtocolError, httpx.ReadError) as error:
            creation = {"disconnect": type(error).__name__}
        else:
            raise AssertionError("expected disconnect on creation")
        previous = runtime.processes["order"]
        assert previous.wait(timeout=10) == 87
        runtime.start("order")
        runtime.ready("order")

        def stable_state():
            state = capture(runtime.client, runtime.urls)
            if len(state["order"]["orders"]) == 1 and state["order"]["orders"][0]["status"] == "CONFIRMED":
                time.sleep(0.15)
                return state if state == capture(runtime.client, runtime.urls) else None

        final = bench.BENCH.eventually(stable_state)
    write_json(directory / "observations.json", {
        "capture_version": 1, "run_id": str(uuid4()), "kind": "real", "scenario": runtime.scenario,
        "order_request": request, "initial_http": initial, "creation": creation, "final_http": final,
        "complete": True, "quiescent": True, "restarts": [
            {"service": "order", "exit_code": previous.returncode, "old_pid": previous.pid,
             "new_pid": runtime.processes["order"].pid}
        ],
    })


def runtime_checks(out, java, jar):
    conformance = out / "conformance"
    if not (conformance / "results.json").exists():
        command = [sys.executable, "-m", "docs.conformance.experiments", "--out", str(conformance),
                   "--jar", str(jar), "--java", java]
        # The existing CLI writes results.json before returning non-zero for expected/actual mismatches.
        result = subprocess.run(command, cwd=bench.ROOT)
        if result.returncode and not (conformance / "results.json").is_file():
            result.check_returncode()
    runtime = out / "runtime"
    runtime.mkdir()
    runtime_plan = read_json(HERE / "runtime-plan.json")
    rows = {}
    for case in runtime_plan["additionalCaptures"]:
        reject = case.get("reject", False)
        target = runtime_plan["expected"]["skipRefund" if case.get("violations")
                                          else "compensated" if reject else "happy"]
        faults = case["faults"]
        if len(faults) > 1:
            capture_joint(runtime, case)
        else:
            bench.take_capture(runtime, case["name"], case["variant"], faults[0] if faults else None,
                               case.get("restart"), reject, target["status"])
        actual = summarize_capture(out, runtime / case["name"])
        expected_faults = sorted([*entry, 1] for entry in faults)
        matched = (all(value == actual[key] for key, value in target.items())
                   and expected_faults == actual["faults"]
                   and [row["service"] for row in actual["restarts"]] ==
                   ([case["restart"]] if case.get("restart") else []))
        rows[case["name"]] = {"case": case["case"], "expected": target, "actual": actual, "matches": matched}
        write_json(runtime / "results.json", rows)
        print(case["name"], actual["status"], actual["balance"], matched, flush=True)
    return rows
