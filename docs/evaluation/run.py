"""Reproduce the Nomolint evaluation with fresh work directories and artifacts."""

import argparse
import csv
import ctypes
import hashlib
import os
import platform
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nomolint.__main__ import read_inputs, report_files, write_json
from nomolint.compare import flatten, graph_edges, label
from nomolint.compiler import compile_model
from nomolint.conformance import read_json
from nomolint.report import configuration
from nomolint.tlc import run_tlc


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MODEL = ROOT / "model"
PLAN = read_json(HERE / "plan.json")
MEASURE = PLAN["measurements"]


def command(args):
    return subprocess.check_output(args, cwd=ROOT, stderr=subprocess.STDOUT,
                                   encoding="utf-8", errors="replace").strip()


def environment(out, java, jar):
    cpu = platform.processor()
    memory = None
    if platform.system() == "Windows":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        installed = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(installed)):
            memory = installed.value * 1024
    elif "SC_PHYS_PAGES" in os.sysconf_names:
        memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    clock_samples = []
    for _ in range(3):
        start = time.perf_counter()
        java_version = command([java, "-version"])
        clock_samples.append(round(time.perf_counter() - start, 3))
    write_json(out / "environment.json", {
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "os": platform.platform(), "processor": cpu, "logicalCpus": os.cpu_count(),
        "ramBytes": memory, "python": sys.version, "java": java_version,
        "javaVersionProbeSeconds": clock_samples,
        "tlcJarSha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
        "tlcHeap": "-Xmx512m", "tlcGc": "-XX:+UseParallelGC",
        "commit": command(["git", "rev-parse", "HEAD"]),
        "trackedStatus": command(["git", "status", "--porcelain", "--untracked-files=no"]),
        "planSha256": hashlib.sha256((HERE / "plan.json").read_bytes()).hexdigest(),
        "lockSha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "measurement": MEASURE,
    })


def save_program(program, directory):
    module = directory / f"{program.metadata['module']}.tla"
    module.write_text(program.tla, encoding="utf-8")
    write_json(module.with_suffix(".map.json"), {"_metadata": program.metadata, **program.mapping})
    return module


def relative(root, path):
    return path.relative_to(root).as_posix()


def result_path(out, run):
    return out / run["config"]


def check(out, java, jar, module, cfg, *, keep_going=False, witness=None, trace=None, graph=None):
    result = run_tlc(java, jar, module, cfg, keep_going=keep_going, witness=witness,
                     trace=trace, graph=graph, timeout=MEASURE["secondsPerTlcProcess"], diagnostics=True)
    result.update(module=relative(out, module), config=relative(out, cfg))
    if result.get("trace"):
        result["trace"] = relative(out, trace)
    if graph and graph.exists():
        result["graph"] = relative(out, graph)
    return result


def timing(runs):
    seconds = [run["seconds"] for run in runs]
    signatures = ("status", "reports", "generated", "distinct", "queued", "exhaustive", "exitCode")
    first = runs[0]
    return {"n": len(seconds), "median": statistics.median(seconds), "min": min(seconds),
            "max": max(seconds),
            "stable": all(all(r.get(k) == first.get(k) for k in signatures) for r in runs)}


def order_inputs(out):
    model, checks, suite = read_inputs(MODEL / "ir")
    programs = {}
    cases = {}
    directory = out / "order"
    directory.mkdir()
    for row in PLAN["order"]:
        name, variant, plan = (row[key] for key in ("case", "variant", "plan"))
        if plan not in programs:
            program = compile_model(model, checks, suite.plans[plan], "Generated" + plan)
            programs[plan] = program, save_program(program, directory)
        program, module = programs[plan]
        inputs = {"rejectConfirmation": True} if row.get("reject") else {}
        baseline = suite.cases.get(name)
        if baseline and (baseline.variant, baseline.plan, baseline.inputs) != (variant, plan, inputs):
            raise ValueError(f"Plan disagrees with the existing suite for {name}")
        configs = {}
        for mode, suffix in (("safety", ""), ("work", ".work"), ("live", ".live")):
            cfg = directory / f"{name}{suffix}.cfg"
            cfg.write_text(program.config(suite.variants[variant], inputs, mode), encoding="utf-8")
            configs[mode] = cfg
        cases[name] = (row, module, configs, suite.plans[plan].model_dump())
    return cases


def formal(out, java, jar):
    cases = order_inputs(out)
    evidence = out / "formal"
    evidence.mkdir()
    rows = {}
    # Keep timings serial and interleave cases across repetitions.
    for repeat in range(1, MEASURE["repetitions"] + 1):
        for name, (expected, module, configs, plan) in cases.items():
            row = rows.setdefault(name, {"expected": expected, "plan": plan,
                                         "parameters": configuration(configs["safety"].read_text())["constants"]})
            for mode, cfg in configs.items():
                repeat_cases = MEASURE["repeatSafety" if mode == "safety" else "repeatProgress"]
                if repeat > 1 and name not in repeat_cases:
                    continue
                result = check(out, java, jar, module, cfg, keep_going=mode == "safety")
                row.setdefault(mode, []).append(result)
                print(name, mode, repeat, result["status"], result.get("distinct"), result["seconds"], flush=True)
                write_json(evidence / "results.json", rows)
    for name, row in rows.items():
        expected, module, configs, _ = cases[name]
        safety, work, live = (row[mode][0] for mode in MEASURE["modes"])
        failures = {"Check_" + prop for prop in expected.get("violations", [])}
        lost = expected.get("lostWork", False)
        row["safetyChecks"] = {
            prop: "violated" if prop in safety["reports"] else "passed" if safety["exhaustive"] else "unknown"
            for prop in configuration(configs["safety"].read_text())["invariants"]
        }
        row["structuralDeadlock"] = (True if "Deadlock" in safety["reports"] else
                                     False if safety["exhaustive"] else None)
        row["timing"] = {mode: timing(row[mode]) for mode in MEASURE["modes"]}
        row["matches"] = (
            safety["exhaustive"] and set(safety["reports"]) == failures
            and work["status"] == ("violated" if lost else "passed")
            and set(work["reports"]) == ({"WorkAvailable"} if lost else set())
            and live["status"] == ("liveness_violation" if lost else "passed")
            and set(live["reports"]) == ({"Live01"} if lost else set())
            and all(stats["stable"] for stats in row["timing"].values())
        )
    write_json(evidence / "results.json", rows)
    return rows


def certificates(out, java, jar, rows):
    evidence = out / "formal"

    def certificate(item):
        name, row = item
        expected = row["expected"]
        safety = row["safety"][0]
        if expected.get("witness") or safety["reports"]:
            witness = "Unreachable_" + expected["witness"] if expected.get("witness") else None
            trace = evidence / f"{name}.search.trace.json"
            result = check(out, java, jar, out / safety["module"], result_path(out, safety),
                           witness=witness, trace=trace)
            row["search"] = result
            expected_properties = {witness} if witness else set(safety["reports"])
            row["matches"] &= (bool(result.get("trace")) and set(result["reports"]) == expected_properties
                               and result["status"] == ("witness" if witness else "violated"))
        for mode in ("work", "live"):
            first = row[mode][0]
            if first["reports"] and mode not in row.get("progressWithTrace", {}):
                trace = evidence / f"{name}.{mode}.trace.json"
                result = check(out, java, jar, module, result_path(out, first), trace=trace)
                row.setdefault("progressWithTrace", {})[mode] = result
        reports = dict(row.get("progressWithTrace", {}))
        if "search" in row:
            reports["search"] = row["search"]
        for mode, result in reports.items():
            if "trace" not in result:
                continue
            prefix = evidence / f"{name}.{mode}.report"
            start = time.perf_counter()
            report_files(result, out / result["module"], result_path(out, result), prefix,
                         trace=out / result["trace"])
            result["reportSeconds"] = round(time.perf_counter() - start, 6)
            result["report"] = relative(out, Path(str(prefix) + ".json"))
        print(name, "evidence", row.get("search", {}).get("status", "progress"), row["matches"], flush=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(certificate, rows.items()))
    write_json(evidence / "results.json", rows)


def comparison(out, java, jar, rows):
    directory = out / "reference"
    directory.mkdir()
    manual = directory / "OrderExecution.tla"
    manual.write_bytes((MODEL / manual.name).read_bytes())

    def compare_case(name):
        config = directory / f"{name}.cfg"
        config.write_bytes((MODEL / "execution" / config.name).read_bytes())
        safety = rows[name]["safety"][0]
        generated = out / safety["module"]
        runs = {}
        edges = {}
        for kind, module, cfg in (("manual", manual, config), ("generated", generated, result_path(out, safety))):
            graph = directory / f"{name}.{kind}.dot"
            run = check(out, java, jar, module, cfg, keep_going=True, graph=graph)
            runs[kind] = run
            if "graph" in run:
                edges[kind] = graph_edges(graph, run["distinct"])
        shared = set(configuration(config.read_text())["invariants"])
        shared_generated = set(rows[name]["safetyChecks"])
        right = {k.removeprefix("Check_") for k in runs["generated"]["reports"]}
        compared = {
            "runs": runs, "sharedInvariants": sorted(shared),
            "generatedOnlyInvariants": sorted({k.removeprefix("Check_") for k in shared_generated} - shared),
            "sameSafety": all(r["exhaustive"] for r in runs.values())
            and set(runs["manual"]["reports"]) == right & shared,
            "sameLabelledGraph": len(edges) == 2 and edges["manual"] == edges["generated"],
            "edges": {k: len(v) for k, v in edges.items()},
        }
        if name.endswith("ResponseLoss"):
            witness = "RecoveredConfirmationUnreachable" if name.startswith("V8") else None
            trace = directory / f"{name}.manual.trace.json"
            run = check(out, java, jar, manual, config, witness=witness, trace=trace)
            generated_run = rows[name]["search"]
            compared["traceRuns"] = {"manual": run, "generated": generated_run}
            if "trace" in run and "trace" in generated_run:
                left = read_json(out / run["trace"])["counterexample"]
                right = read_json(out / generated_run["trace"])["counterexample"]
                compared["trace"] = {
                    "states": len(right["state"]),
                    "sameData": [[n, flatten(state)] for n, state in left["state"]] == right["state"],
                    "sameLabels": [step[1]["name"] for step in left["action"]]
                    == [label(step[1]["name"]) for step in right["action"]],
                }
        print(name, "reference", compared["sameSafety"], compared["sameLabelledGraph"], flush=True)
        return name, compared

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(compare_case, PLAN["comparison"]["cases"]))
    write_json(directory / "results.json", results)
    return results


def formal_csv(out, rows):
    with (out / "formal" / "runs.csv").open("w", encoding="utf-8", newline="") as stream:
        fields = ["case", "mode", "repeat", "status", "exhaustive", "generated", "distinct",
                  "queued", "seconds", "tlcElapsed", "exitCode", "reports", "module", "config", "trace",
                  "report", "reportSeconds"]
        table = csv.DictWriter(stream, fields, extrasaction="ignore")
        table.writeheader()
        for name, row in rows.items():
            for mode in (*MEASURE["modes"], "search"):
                runs = [row[mode]] if mode == "search" and mode in row else row.get(mode, [])
                for repeat, run in enumerate(runs, 1):
                    table.writerow(dict(run, case=name, mode=mode, repeat=repeat,
                                        reports=" ".join(run["reports"])))
            for mode, run in row.get("progressWithTrace", {}).items():
                table.writerow(dict(run, case=name, mode=f"{mode}_with_trace",
                                    reports=" ".join(run["reports"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new directory for this run")
    parser.add_argument("--java", default=os.getenv("TLC_JAVA", "java"))
    parser.add_argument("--jar", type=Path, default=os.getenv("TLA2TOOLS"))
    parser.add_argument("--phase", choices=("all", "formal", "evidence", "runtime"), default="all")
    args = parser.parse_args()
    if not args.jar or not args.jar.is_file():
        parser.error("set TLA2TOOLS or pass --jar to an existing TLC jar")
    out, jar = args.out.resolve(), args.jar.resolve()
    if args.phase in ("all", "formal"):
        out.mkdir(parents=True)
        environment(out, args.java, jar)
        formal(out, args.java, jar)
    if args.phase in ("all", "evidence"):
        from docs.evaluation.supplement import license_checks, timing_probes
        rows = read_json(out / "formal" / "results.json")
        certificates(out, args.java, jar, rows)
        formal_csv(out, rows)
        comparison(out, args.java, jar, rows)
        license_checks(out, args.java, jar)
        timing_probes(out, args.java, jar, rows)
    if args.phase in ("all", "runtime"):
        from docs.evaluation.supplement import runtime_checks
        runtime_checks(out, args.java, jar)


if __name__ == "__main__":
    main()
