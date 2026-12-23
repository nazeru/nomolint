"""Run the local TLC jar in isolation and classify its complete output."""
import json
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path


def classify(output, code, witness=None):
    reports = Counter(re.findall(r"^Error: Invariant (\w+) is violated", output, re.M))
    errors = [line for line in output.splitlines() if line.startswith("Error:")
              and not re.match(r"Error: (Invariant \w+ is violated|The behavior up to this point is:)", line)]
    stats = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, "
                      r"([\d,]+) states left on queue", output)
    if errors or not stats or code not in (0, 12) or "Finished in " not in output:
        raise RuntimeError("\n".join(errors) + "\n" + output[-1800:])
    generated, distinct, queued = (int(n.replace(",", "")) for n in stats.groups())
    complete = (code == 0 and queued == 0 and "Model checking completed" in output)
    if reports:
        status = "witness" if witness and set(reports) == {witness} else "violated"
    elif complete and distinct and "No error has been found" in output:
        status = "unreachable" if witness else "passed"
    else:
        raise RuntimeError("Inconclusive TLC output\n" + output[-1000:])
    return dict(status=status, reports=dict(reports), exitCode=code, exhaustive=complete,
                generated=generated, distinct=distinct, queued=queued)


def run_tlc(java, jar, module, config, keep_going=False, witness=None, trace=None, graph=None):
    if keep_going and (trace or witness):
        raise ValueError("use a separate first-error run for traces and witnesses")
    if witness and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", witness):
        raise ValueError("expected a predicate name")
    with tempfile.TemporaryDirectory(prefix="nomolint-") as directory:
        work = Path(directory)
        shutil.copyfile(module, work / module.name)
        shutil.copyfile(config, work / config.name)
        flags = ["-workers", "1", "-fp", "0", "-seed", "1", "-noGenerateSpecTE",
                 "-config", config.name]
        if keep_going:
            flags += ["-continue"]
        if witness:
            flags += ["-inv", witness]
        if trace:
            flags += ["-dumpTrace", "json", "trace.json"]
        if graph:
            flags += ["-dump", "dot,actionlabels", "graph.dot"]
        flags.append(module.name)
        start = time.monotonic()
        proc = subprocess.run([java, "-Xmx512m", "-XX:+UseParallelGC", "-jar",
                               str(jar.resolve(strict=True)), *flags], cwd=work, text=True,
                              encoding="utf-8", errors="replace", stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        seconds = round(time.monotonic() - start, 3)
        result = classify(proc.stdout, proc.returncode, witness)
        version = next((s for s in proc.stdout.splitlines() if s.startswith("TLC2")), None)
        result.update(tlc=version, seconds=seconds, args=flags)
        if graph:
            graph.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / "graph.dot", graph)
        if trace and result["reports"]:
            data = json.loads((work / "trace.json").read_bytes())["counterexample"]
            if not data["state"]:
                raise RuntimeError("empty TLC trace")
            trace.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / "trace.json", trace)
            result["trace"] = trace.name
        return result
