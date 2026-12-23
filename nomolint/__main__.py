import argparse
import json
import math
import os
from pathlib import Path

from .compiler import compile_model
from .ir import Case, Checks, Model, Suite, require, unique


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_inputs(folder):
    def pairs(entries):
        unique(k for k, _ in entries)
        return dict(entries)

    def load(cls, name):
        data = json.loads((folder / name).read_text(encoding="utf-8"), object_pairs_hook=pairs)
        return cls.model_validate(data)

    filename = "model.json" if (folder / "model.json").exists() else "order.json"
    return load(Model, filename), load(Checks, "checks.json"), load(Suite, "suite.json")


def generate(folder, out):
    model, checks, suite = read_inputs(folder)
    files = {}
    programs = {}
    for plan, settings in suite.plans.items():
        module = "Generated" + plan
        program = compile_model(model, checks, settings, module)
        programs[plan] = program
        files[module + ".tla"] = program.tla
        files[module + ".map.json"] = json.dumps({"_metadata": program.metadata, **program.mapping},
                                                  indent=2) + "\n"
    if not suite.cases:
        unique(v + p for v in suite.variants for p in suite.plans)
        suite.cases = {v + p: Case(variant=v, plan=p) for v in suite.variants for p in suite.plans}
    for name, case in suite.cases.items():
        require(case.plan in programs and case.variant in suite.variants, f"{name}: unknown plan or variant")
        require(not (case.witness and case.violation), f"{name}: conflicting targets")
        require(not case.witness or case.witness in checks.witnesses, f"{name}: unknown witness")
        require(not case.violation or case.violation in checks.invariants, f"{name}: unknown invariant")
        program = programs[case.plan]
        settings = suite.variants[case.variant]
        files[name + ".cfg"] = program.config(settings, case.inputs)
        if case.progress:
            for mode in ("work", "live"):
                files[f"{name}.{mode}.cfg"] = program.config(settings, case.inputs, mode)
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (out / name).write_text(content, encoding="utf-8")
    return suite.cases


def report_paths(prefix):
    return tuple(prefix.with_name(prefix.name + suffix) for suffix in (".json", ".md"))


def require_distinct_paths(outputs, inputs):
    resolved = [path.resolve() for path in outputs if path is not None]
    require(len(resolved) == len(set(resolved)), "output files must have different paths")
    require(not set(resolved).intersection(path.resolve() for path in inputs if path is not None),
            "an output path would overwrite an input")


def report_files(result, module, config, out, trace=None, source_map=None):
    from .report import build_report, render_markdown

    issues = []

    def optional_json(path, label):
        if path is None:
            return None
        try:
            data = json.loads(path.read_bytes())
            require(isinstance(data, dict), "expected a JSON object")
            if label == "source map":
                require(isinstance(data.get("_metadata", {}), dict), "expected _metadata to be an object")
            return data
        except (ValueError, OSError) as error:
            issues.append(f"Could not read {label} {path.name}: {error}")
            return None

    source_map = source_map or module.with_suffix(".map.json")
    artifacts = {"module": module.name, "config": config.name, "map": source_map.name}
    if trace:
        artifacts["trace"] = trace.name
    json_path, markdown_path = report_paths(out)
    require_distinct_paths((json_path, markdown_path), (module, config, source_map, trace))
    report = build_report(result, module.read_text(encoding="utf-8"), config.read_text(encoding="utf-8"),
                          optional_json(source_map, "source map"), optional_json(trace, "TLC trace"),
                          artifacts=artifacts, issues=issues)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(json_path, report)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")


def positive_seconds(value):
    seconds = float(value)
    if seconds <= 0 or not math.isfinite(seconds):
        raise argparse.ArgumentTypeError("expected a positive finite number of seconds")
    return seconds


def conformance_command(args):
    from .conformance import EXITS, Trace, check, read_json, render_markdown

    outputs = (*report_paths(args.out), args.normalized) if args.out else (args.normalized,)
    capture_inputs = ((args.capture / "observations.json",
                       *(args.capture / f"{service}.jsonl" for service in ("order", "payment", "inventory")))
                      if args.capture else (args.trace,))
    require_distinct_paths(outputs, (*capture_inputs, args.map,
                                     *(args.input / name for name in
                                       ("model.json", "order.json", "suite.json", "checks.json"))))
    report = {
        "verdict": "INCONCLUSIVE", "model": {"case": args.case}, "run": {},
        "issues": [], "contradictions": [], "ambiguities": [], "observations": [], "path": [],
        "conflict": None, "business": {"observed": {"status": "unavailable"},
                                      "witness": {"status": "unavailable"}},
        "search": {"seconds": 0, "timeoutSeconds": args.timeout, "maxObservations": args.max_observations, "runs": []},
    }
    try:
        model, checks, suite = read_inputs(args.input)
        case = suite.cases.get(args.case)
        if case is None and not suite.cases:
            case = next((Case(variant=v, plan=p) for v in suite.variants for p in suite.plans
                         if v + p == args.case), None)
        require(case is not None, f"unknown suite case {args.case}")
        program = compile_model(model, checks, suite.plans[case.plan], "Generated" + case.plan)
        policies = suite.variants[case.variant]
        cfg = program.config(policies, case.inputs)
        info = {"case": args.case, "variant": case.variant, "plan": case.plan,
                "inputs": {**program.inputs, **case.inputs}, "policies": policies,
                "module": program.metadata["module"], "moduleSha256": program.metadata["moduleSha256"],
                "faultRules": program.metadata["faultRules"]}
        report["model"] = info
        if args.capture:
            from .conformance_bench import Capture

            require(model.version == 1 and set(program.inputs) ==
                    {"initialStock", "initialBalance", "rejectConfirmation"}
                    and case.variant in {"V2", "V3", "V4", "V6", "V7", "V8"},
                    "order capture adapter is incompatible with this model")
            capture = Capture(args.capture)
            trace = capture.normalize("Step_RestartOrder" in program.mapping)
            require(trace.implementation in {"V2", "V3", "V4", "V6", "V7", "V8"},
                    "unsupported order implementation variant")
        else:
            trace = Trace.model_validate(read_json(args.trace))
        report["run"] = {"id": trace.run, "saga": trace.saga, "implementation": trace.implementation,
                         "provenance": trace.provenance}
        report["business"]["observed"] = trace.business
        report["ambiguities"] = trace.ambiguities
        if args.inputs_from_trace:
            require(trace.inputs.keys() == program.inputs.keys(), "capture input bindings are incomplete")
            cfg = program.config(policies, trace.inputs)
            info["inputs"] = trace.inputs
        if args.normalized:
            args.normalized.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.normalized, trace.model_dump(mode="json"))
        require(trace.implementation == case.variant or args.compare_variant,
                "implementation variant differs from the model. Use --compare-variant for an intentional comparison.")
        mapping = read_json(args.map) if args.map else {"_metadata": program.metadata, **program.mapping}
        report = check(program, cfg, trace, mapping, java=args.java, jar=args.jar, model_info=info,
                       timeout=args.timeout, max_observations=args.max_observations, diagnose=not args.no_prefix)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
        report["issues"].append(str(error))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        json_path, markdown_path = report_paths(args.out)
        write_json(json_path, report)
        markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return EXITS[report["verdict"]]


def main():
    parser = argparse.ArgumentParser(prog="python -m nomolint")
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate")
    gen.add_argument("--input", type=Path, default=Path("model/ir"))
    gen.add_argument("--out", type=Path, default=Path("model/generated"))
    schema = commands.add_parser("schema")
    schema.add_argument("--out", type=Path, default=Path("model/ir"))
    run = commands.add_parser("run")
    run.add_argument("module", type=Path)
    run.add_argument("config", type=Path)
    run.add_argument("--java", default=os.getenv("TLC_JAVA", "java"))
    run.add_argument("--jar", type=Path, default=os.getenv("TLA2TOOLS"))
    run.add_argument("--continue", dest="keep_going", action="store_true")
    run.add_argument("--witness", help="name of a negated predicate to add via -inv")
    run.add_argument("--trace", type=Path)
    run.add_argument("--result", type=Path)
    run.add_argument("--report", type=Path, metavar="PREFIX", help="write PREFIX.json and PREFIX.md")
    run.add_argument("--map", type=Path, help="source map override for --report")
    run.add_argument("--timeout", type=positive_seconds, metavar="SECONDS")
    report = commands.add_parser("report", help="explain a saved TLC run without running Java")
    report.add_argument("module", type=Path)
    report.add_argument("config", type=Path)
    saved = report.add_mutually_exclusive_group(required=True)
    saved.add_argument("--result", type=Path, help="JSON saved by run --result")
    saved.add_argument("--log", type=Path, help="plain TLC output")
    report.add_argument("--exit-code", type=int, help="TLC process code for --log")
    report.add_argument("--witness", help="name of the negated predicate checked by --log")
    report.add_argument("--trace", type=Path, help="TLC JSON trace override")
    report.add_argument("--map", type=Path, help="source map override")
    report.add_argument("--out", type=Path, required=True, metavar="PREFIX")
    conform = commands.add_parser("conformance", help="check execution observations against a generated IR case")
    conform.add_argument("case", help="name from suite.json")
    conform.add_argument("--input", type=Path, default=Path("model/ir"))
    traces = conform.add_mutually_exclusive_group(required=True)
    traces.add_argument("--trace", type=Path, help="normalized version 1 trace JSON")
    traces.add_argument("--capture", type=Path, help="order bench directory with observations.json and service JSONL")
    conform.add_argument("--normalized", type=Path, help="write the normalized trace to JSON")
    conform.add_argument("--compare-variant", action="store_true", help="allow deliberate cross-variant checks")
    conform.add_argument("--inputs-from-trace", action="store_true", help="bind model inputs from the capture")
    conform.add_argument("--map", type=Path, help="validate and use an explicit source map")
    conform.add_argument("--java", default=os.getenv("TLC_JAVA", "java"))
    conform.add_argument("--jar", type=Path, default=os.getenv("TLA2TOOLS"))
    conform.add_argument("--timeout", type=positive_seconds, default=90)
    conform.add_argument("--max-observations", type=int, default=300)
    conform.add_argument("--no-prefix", action="store_true", help="skip additional conflicting prefix searches")
    conform.add_argument("--out", type=Path, metavar="PREFIX", help="write PREFIX.json and PREFIX.md")
    args = parser.parse_args()
    try:
        if args.command == "generate":
            generate(args.input, args.out)
        elif args.command == "schema":
            args.out.mkdir(parents=True, exist_ok=True)
            for cls in (Model, Suite, Checks):
                write_json(args.out / f"{cls.__name__.lower()}.schema.json", cls.export_schema())
        elif args.command == "conformance":
            return conformance_command(args)
        elif args.command == "report":
            from .tlc import inspect_output
            if args.result:
                if args.exit_code is not None or args.witness:
                    parser.error("--exit-code and --witness apply to --log")
                result = json.loads(args.result.read_bytes())
                require(isinstance(result, dict) and "status" in result
                        and isinstance(result.get("reports"), dict), "expected one TLC run result")
            else:
                result = inspect_output(args.log.read_text(encoding="utf-8"), args.exit_code, args.witness)
            trace = args.trace
            if args.result and trace is None and result.get("trace"):
                trace = args.result.parent / result["trace"]
            require_distinct_paths(report_paths(args.out), (args.result, args.log))
            report_files(result, args.module, args.config, args.out, trace, args.map)
        else:
            from .tlc import run_tlc
            if not args.jar:
                parser.error("set TLA2TOOLS or pass --jar")
            if args.map and not args.report:
                parser.error("--map applies to --report")
            trace = args.trace
            if args.report and trace is None and not args.keep_going:
                trace = args.report.with_name(args.report.name + ".trace.json")
            outputs = (trace, args.result)
            if args.report:
                outputs += report_paths(args.report)
            require_distinct_paths(outputs, (args.module, args.config, args.map or args.module.with_suffix(".map.json")))
            result = run_tlc(args.java, args.jar, args.module, args.config,
                             args.keep_going, args.witness, trace,
                             timeout=args.timeout, diagnostics=True)
            saved_trace = trace if "trace" in result else None
            if args.result:
                args.result.parent.mkdir(parents=True, exist_ok=True)
                if saved_trace:
                    try:
                        result["trace"] = Path(os.path.relpath(saved_trace, args.result.parent)).as_posix()
                    except ValueError:  # Paths on different Windows drives.
                        result["trace"] = saved_trace.resolve().as_posix()
                write_json(args.result, result)
            if args.report:
                report_files(result, args.module, args.config, args.report, saved_trace, args.map)
            print(json.dumps(result, indent=2))
            if result["status"] in ("error", "incomplete"):
                return 2
            return 0 if result["status"] in ("passed", "witness") else 1
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
