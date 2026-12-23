"""Exhaustive safety checks and separate first-error traces for a declarative suite."""
import argparse
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .__main__ import generate, write_json
from .tlc import run_tlc


def run_suite(folder, out, java, jar):
    cases = generate(folder, out)
    evidence = out / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)

    def check(name):
        case = cases[name]
        module = out / f"Generated{case.plan}.tla"
        config = out / f"{name}.cfg"
        safety = run_tlc(java, jar, module, config, keep_going=True)
        expected = {"Check_" + case.violation} if case.violation else set()
        matched = safety["exhaustive"] and set(safety["reports"]) == expected
        result = {"safety": safety}
        if case.witness or case.violation:
            witness = "Unreachable_" + case.witness if case.witness else None
            search = run_tlc(java, jar, module, config, witness=witness,
                             trace=evidence / f"{name}.json")
            result["search"] = search
            matched &= (search["status"] == ("witness" if witness else "violated")
                        and set(search["reports"]) == ({witness} if witness else expected)
                        and "trace" in search)
        result["matched"] = matched
        return result

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip(cases, pool.map(check, cases), strict=True))
    write_json(evidence / "cases.json", results)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("model/ir"))
    parser.add_argument("--out", type=Path, default=Path("model/generated"))
    parser.add_argument("--java", default=os.getenv("TLC_JAVA", "java"))
    parser.add_argument("--jar", type=Path, default=os.getenv("TLA2TOOLS"))
    args = parser.parse_args()
    if not args.jar:
        parser.error("set TLA2TOOLS or pass --jar")
    results = run_suite(args.input, args.out, args.java, args.jar)
    for name, result in results.items():
        safety = result["safety"]
        print(name, safety["status"], safety["distinct"], safety["reports"],
              result.get("search", {}).get("status", ""), "OK" if result["matched"] else "MISMATCH")
    return 0 if all(r["matched"] for r in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
