"""Run the local TLC jar in isolation and classify its complete output."""
import json
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from hashlib import sha256
from pathlib import Path


INVARIANT = r"Error: Invariant (\w+) is violated\b"
TEMPORAL = r"Error: Temporal property (\w+) was violated\b"
DEADLOCK = r"Error: Deadlock reached\."
COUNTEREXAMPLE_MESSAGE = re.compile(
    rf"{INVARIANT}|{TEMPORAL}|{DEADLOCK}|Error: (?:Temporal properties were violated\.|"
    r"The behavior up to this point is:|The following behavior constitutes a counter-example:)"
)
STATE_COUNTS = (r"([\d,\u00a0\u202f]+) states generated(?: \([^\n]*?\))?, "
                r"([\d,\u00a0\u202f]+) distinct states found(?: \([^\n]*?\))?, "
                r"([\d,\u00a0\u202f]+) states left on queue")


def inspect_output(output, code, witness=None, *, interrupted=None):
    """Retain TLC findings and partial statistics even when a run cannot finish."""
    reports = Counter(re.findall("^" + INVARIANT, output, re.M))
    temporal = re.findall("^" + TEMPORAL, output, re.M)
    reports.update(temporal)
    deadlock = bool(re.search("^" + DEADLOCK, output, re.M))
    if deadlock:
        reports["Deadlock"] += 1
    temporal_failure = temporal or "Error: Temporal properties were violated." in output
    errors = [line for line in output.splitlines()
              if line.startswith("Error:") and not COUNTEREXAMPLE_MESSAGE.match(line)]
    stats = re.findall("^" + STATE_COUNTS, output, re.M)
    counts = stats or re.findall(r"^Progress\([^\n]*?: " + STATE_COUNTS, output, re.M)
    detail = {}
    if counts:
        detail.update(zip(("generated", "distinct", "queued"),
                          (int(re.sub(r"\D", "", n)) for n in counts[-1]), strict=True))
        if not stats:
            detail["statistics"] = "progress"
    finish = re.findall(r"^Finished in (.+?)(?: at .*)?$", output, re.M)
    if finish:
        detail["tlcElapsed"] = finish[-1]
    if temporal_failure:
        stutter = re.search(r"^State (\d+): Stuttering", output, re.M)
        back = re.search(r"^Back to state (\d+)", output, re.I | re.M)
        if stutter:
            detail["loop"] = {"kind": "stuttering", "startState": int(stutter[1]) - 1}
        elif back:
            detail["loop"] = {"kind": "cycle", "startState": int(back[1])}
        detail["temporalProperties"] = list(dict.fromkeys(temporal))
    complete = (code in (None, 0) and bool(stats) and detail.get("queued") == 0 and bool(finish)
                and "Model checking completed" in output)
    unexpected_code = code not in (None, 0, 11, 12, 13)
    inconsistent_code = (code == 11 and not deadlock or code == 13 and not temporal_failure
                         or code == 12 and not (reports and not deadlock and not temporal_failure))
    if interrupted or code in (-2, -15, -1073741510, 3221225786):
        status = "incomplete"
        errors.append(interrupted or "TLC was interrupted.")
    elif errors or unexpected_code:
        status = "error"
        if not errors:
            errors.append(f"TLC exited with code {code}.")
    elif not (stats and finish) or inconsistent_code:
        status = "incomplete"
        errors.append("TLC output does not establish a completed check.")
    elif deadlock:
        status = "deadlock"
    elif temporal_failure:
        status = "liveness_violation"
    elif reports:
        status = "witness" if witness and set(reports) == {witness} else "violated"
    elif complete and detail["distinct"] and "No error has been found" in output:
        status = "unreachable" if witness else "passed"
    else:
        status = "incomplete"
        errors.append("TLC output does not establish a verdict.")
    if errors:
        detail.update(messages=errors, outputTail=output[-1800:])
    return dict(status=status, reports=dict(reports), exitCode=code,
                exhaustive=complete and status not in ("error", "incomplete"), **detail)


def require_verdict(result):
    if result["status"] in ("error", "incomplete"):
        raise RuntimeError("\n".join([*result["messages"], result.get("outputTail", "")]))
    return result


def classify(output, code, witness=None):
    return require_verdict(inspect_output(output, code, witness))


def trace_digest(document):
    return sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()


def run_tlc(java, jar, module, config, keep_going=False, witness=None, trace=None, graph=None,
            *, timeout=None, diagnostics=False):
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
        command = [java, "-Xmx512m", "-XX:+UseParallelGC", "-jar", str(jar.resolve()), *flags]
        try:
            proc = subprocess.run(command, cwd=work, text=True, encoding="utf-8",
                                  errors="replace", stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=timeout)
            output = proc.stdout
            result = inspect_output(output, proc.returncode, witness)
        except subprocess.TimeoutExpired as error:
            output = error.stdout or ""
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            result = inspect_output(output, None, witness, interrupted=f"TLC exceeded {timeout:g} s.")
        except OSError as error:
            output = ""
            result = dict(status="error", reports={}, exitCode=None, exhaustive=False,
                          messages=[str(error)])
        seconds = round(time.monotonic() - start, 3)
        version = next((s for s in output.splitlines() if s.startswith("TLC2")), None)
        result.update(tlc=version, seconds=seconds, args=flags)
        for key, path in (("moduleSha256", work / module.name), ("configSha256", work / config.name)):
            result[key] = sha256(path.read_text(encoding="utf-8").encode()).hexdigest()
        if diagnostics and result["status"] in ("error", "incomplete"):
            return result
        require_verdict(result)
        if graph:
            graph.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / "graph.dot", graph)
        if trace and (result["reports"] or result["status"] == "liveness_violation"):
            try:
                save_trace(work / "trace.json", trace, result)
            except (OSError, ValueError, KeyError, TypeError) as error:
                if not diagnostics:
                    raise RuntimeError(f"Could not save TLC trace: {error}") from error
                result["traceIssue"] = f"Could not save TLC trace: {error}"
        return result


def save_trace(source, target, result):
    document = json.loads(source.read_bytes())
    data = document["counterexample"]
    if not data["state"]:
        raise ValueError("empty TLC trace")
    if "loop" in result:
        if result["loop"]["startState"] not in {i for i, _ in data["state"]}:
            raise ValueError("invalid TLC loop index")
        data["loop"] = result["loop"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if "loop" in result:
        target.write_text(json.dumps(document) + "\n", encoding="utf-8")
    else:
        shutil.copyfile(source, target)
    result["trace"] = target.name
    result["traceSha256"] = trace_digest(document)
