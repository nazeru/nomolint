import argparse
import json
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
        files[module + ".map.json"] = json.dumps(program.mapping, indent=2) + "\n"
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
    args = parser.parse_args()
    try:
        if args.command == "generate":
            generate(args.input, args.out)
        elif args.command == "schema":
            args.out.mkdir(parents=True, exist_ok=True)
            for cls in (Model, Suite, Checks):
                write_json(args.out / f"{cls.__name__.lower()}.schema.json", cls.export_schema())
        else:
            from .tlc import run_tlc
            if not args.jar:
                parser.error("set TLA2TOOLS or pass --jar")
            result = run_tlc(args.java, args.jar, args.module, args.config,
                             args.keep_going, args.witness, args.trace)
            if args.result:
                args.result.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.result, result)
            print(json.dumps(result, indent=2))
            return 0 if result["status"] in ("passed", "witness") else 1
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
