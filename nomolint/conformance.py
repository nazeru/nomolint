"""Check a partially ordered observation trace with the compiler's TLC actions."""
import json
import re
import tempfile
import time
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Literal

from pydantic import Field

from .ir import Schema, require
from .report import configuration, delta, source_binding
from .tlc import run_tlc


Verdict = Literal["CONFORMANT", "INCONSISTENT", "INCONCLUSIVE"]
EXITS: dict[Verdict, int] = {"CONFORMANT": 0, "INCONSISTENT": 1, "INCONCLUSIVE": 2}
STATE_SAMPLE = "@state"
IDENTIFIER = r"[A-Za-z][A-Za-z0-9_]*"
PATH = re.compile(rf"(before|after)\.({IDENTIFIER}(?:\.{IDENTIFIER})*)")


class Observation(Schema):
    id: str = Field(min_length=1)
    after: list[str] = Field(default_factory=list)
    action_id: str | None = None
    actions: list[str] = Field(min_length=1)
    allow_absent_actions: bool = False
    values: dict[str, object] = Field(default_factory=dict)
    events: list[dict] = Field(min_length=1)


class Trace(Schema):
    version: Literal[1]
    run: str = Field(min_length=1)
    saga: str = Field(min_length=1)
    implementation: str = Field(min_length=1)
    inputs: dict[str, bool | int]
    complete: bool
    hidden: list[str] = Field(default_factory=list)
    observations: list[Observation]
    auxiliary: list[dict] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    contradictions: list[dict] = Field(default_factory=list)
    business: dict = Field(default_factory=dict)
    provenance: dict = Field(default_factory=dict)


def decode_json(data):
    def object_pairs(items):
        result = dict(items)
        require(len(result) == len(items), "duplicate JSON keys")
        return result

    def invalid_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")

    return json.loads(data, object_pairs_hook=object_pairs, parse_constant=invalid_constant)


def read_json(path):
    return decode_json(path.read_bytes())


def tla_value(value):
    if type(value) is bool:
        return "TRUE" if value else "FALSE"
    if type(value) is int:
        require(-(2**31) <= value < 2**31, "TLC integer out of range")
        return str(value)
    if isinstance(value, str):
        require(value.isascii() and value.isprintable() or value == "",
                "expected a printable ASCII model value")
        return json.dumps(value)
    if isinstance(value, list):
        return "<<" + ", ".join(map(tla_value, value)) + ">>"
    if isinstance(value, dict):
        require(value and all(re.fullmatch(IDENTIFIER, key) for key in value), "invalid record fields")
        return "[" + ", ".join(f"{key} |-> {tla_value(item)}" for key, item in value.items()) + "]"
    raise ValueError(f"no TLC literal for {value!r}")


def expectation(path, value, variables):
    match = PATH.fullmatch(path)
    require(match, f"invalid projection {path}")
    moment, parts = match.groups()
    root, *fields = parts.split(".")
    require(root in variables, f"unknown model variable {root}")
    expr = root + ("'" if moment == "after" else "")
    guards = []
    for field in fields:
        if field == "length":
            expr = f"Len({expr})"
        elif field == "last":
            guards.append(f"Len({expr}) > 0")
            expr = f"{expr}[Len({expr})]"
        elif field.startswith(("each_", "sum_")):
            operation, item = field.split("_", 1)
            require(re.fullmatch(IDENTIFIER, item), f"invalid sequence field in {path}")
            expr = f"[tcIndex \\in 1..Len({expr}) |-> {expr}[tcIndex].{item}]"
            if operation == "sum":
                expr = f"Sum_({expr})"
        else:
            expr += "." + field
    predicate = f"{expr} = {tla_value(value)}"
    for guard in reversed(guards):
        predicate = f"IF {guard} THEN {predicate} ELSE FALSE"
    return predicate


def number_set(numbers):
    return "{" + ", ".join(map(str, sorted(numbers))) + "}"


def projected_value(path, before, after):
    moment, parts = PATH.fullmatch(path).groups()
    value = before if moment == "before" else after
    for field in parts.split("."):
        if field == "length":
            value = len(value)
        elif field == "last":
            if not value:
                return None
            value = value[-1]
        elif field.startswith(("each_", "sum_")):
            operation, item = field.split("_", 1)
            values = [entry[item] for entry in value]
            value = sum(values) if operation == "sum" else values
        else:
            value = value[field]
    return value


def prepare(program, source_map, trace):
    entries = program.mapping
    require(isinstance(source_map, dict) and source_map.get("_metadata") == program.metadata
            and all(source_map.get(name) == entry for name, entry in entries.items()),
            "Source map is missing or does not match the compiled model.")
    by_id = {obs.id: obs for obs in trace.observations}
    require(len(by_id) == len(trace.observations), "duplicate observation IDs")
    graph = {obs.id: obs.after for obs in trace.observations}
    require(all(parent in by_id for parents in graph.values() for parent in parents),
            "unknown predecessor")
    contradictions = list(trace.contradictions)
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        contradictions.append({"issue": "causal cycle", "cycle": error.args[1]})
        order = list(by_id)
    numbers = {key: i for i, key in enumerate(order, 1)}
    variables = program.metadata["variables"]
    require(set(trace.hidden) <= set(entries), "unknown hidden action")
    require(not set(trace.hidden) & {a for obs in trace.observations for a in obs.actions},
            "an action cannot be both hidden and observed")
    require(not set(variables) & {"tcDone", "tcAction", "tcBusiness"}, "monitor variable collision")
    allowed = {}
    observations = {}
    for key in order:
        obs = by_id[key]
        matches = {}
        require(len(set(obs.actions)) == len(obs.actions), f"{key}: duplicate candidate action")
        for name in obs.actions:
            if name == STATE_SAMPLE:
                require(obs.action_id is None and len(obs.actions) == 1, f"{key}: invalid state sample")
            elif name in entries:
                sources = entries[name]["sources"]
                require(obs.action_id and any(src["action_id"] == obs.action_id for src in sources),
                        f"{key}: {name} has no source binding for {obs.action_id}")
            else:
                # A declaration may cover actions generated only in other fault plans.
                require(obs.allow_absent_actions, f"{key}: unknown model action {name}")
                continue
            matches[name] = source_binding(source_map[name]) if name in entries else None
            allowed.setdefault(name, []).append((numbers[key], obs))
        predicates = [expectation(path, value, variables) for path, value in obs.values.items()]
        observations[numbers[key]] = {
            **obs.model_dump(), "candidates": matches, "predicates": predicates,
        }
    return numbers, allowed, observations, contradictions


def monitor(program, allowed, observations, numbers, hidden):
    """Append a synchronous product with the observation DAG to the original module."""
    checks = [name for name in program.invariants if name != "TypeOK"]
    business = ", ".join(f"{name} |-> {name}" for name in checks)
    snapshot = f"[{business}]" if business else "TRUE"
    lines = [
        "CONSTANT tcGoal",
        "VARIABLES tcDone, tcAction, tcBusiness",
        f"TCBusiness == {snapshot}",
        'TCInit == Init /\\ tcDone = {} /\\ tcAction = "" /\\ tcBusiness = TCBusiness',
        "TCWitness == ~(tcGoal \\subseteq tcDone)",
    ]
    for name, candidates in allowed.items():
        clauses = []
        for number, obs in candidates:
            preds = [number_set(numbers[parent] for parent in obs.after) + " \\subseteq tcDone",
                     f"{number} \\notin tcDone", *observations[number]["predicates"],
                     f"tcDone' = tcDone \\cup {{{number}}}"]
            clauses.append(" /\\ ".join(f"({pred})" for pred in preds))
        sample = name == STATE_SAMPLE
        base = "UNCHANGED vars" if sample else name
        label = "TCSample" if sample else "TC_" + name
        lines.append(f"{label} ==\n    /\\ {base}\n    /\\ ("
                     + "\n         \\/ ".join(f"({clause})" for clause in clauses)
                     + f")\n    /\\ tcAction' = {tla_value(name)}\n    /\\ tcBusiness' = TCBusiness'")
    for name in hidden:
        lines.append(f"TC_{name} == {name} /\\ UNCHANGED tcDone /\\ "
                     f"tcAction' = {tla_value(name)} /\\ tcBusiness' = TCBusiness'")
    labels = ["TCSample" if name == STATE_SAMPLE else "TC_" + name for name in [*allowed, *hidden]]
    lines.append("TCNext ==\n    \\/ " + "\n    \\/ ".join(labels) if labels else "TCNext == FALSE")
    return program.tla.removesuffix("====\n") + "\n".join(lines) + "\n====\n"


def witness_path(document, observations, program, goal):
    records = document["counterexample"]["state"]
    require([number for number, _ in records] == list(range(1, len(records) + 1)) and records,
            "invalid TLC witness states")
    path = []
    done = set()
    failures = set()
    variables = program.metadata["variables"]
    before = {}
    for number, state in records:
        now = set(state["tcDone"])
        action = state["tcAction"]
        added = now - done
        require(done <= now and len(added) <= 1 and (number != 1 or not now), "invalid witness cursor")
        obs = observations[next(iter(added))] if added else None
        require(not obs or action in obs["candidates"], "witness action differs from observation")
        changes = delta(before, {name: state[name] for name in variables},
                        variables, program.metadata.get("observations", []))
        binding = (source_binding(program.mapping[action]) if action in program.mapping else None)
        values = state["tcBusiness"]
        if isinstance(values, dict):
            failures.update(name for name, verdict in values.items() if verdict is False)
        comparisons = []
        for projection, observed in (obs["values"].items() if obs else ()):
            model_value = projected_value(projection, before, state)
            comparisons.append({"projection": projection, "modelValue": model_value, "observed": observed,
                                "matches": json.dumps(model_value, sort_keys=True) ==
                                json.dumps(observed, sort_keys=True)})
        path.append({"state": number, "action": action or None, "observation": obs["id"] if obs else None,
                     "binding": binding, "changes": changes, "comparisons": comparisons})
        before = {name: state[name] for name in variables}
        done = now
    require(set(goal) <= done, "TLC witness did not consume the target observations")
    return path, sorted(failures)


def check(program, config, trace, source_map, *, java, jar, model_info=None,
          timeout=90, max_observations=300, diagnose=True):
    """Check one captured execution. Search failures never prove inconsistency."""
    start = time.monotonic()
    report = {"verdict": "INCONCLUSIVE", "model": model_info or {},
              "run": {"id": trace.run, "saga": trace.saga, "implementation": trace.implementation,
                      "provenance": trace.provenance},
              "issues": list(trace.missing), "ambiguities": list(trace.ambiguities),
              "contradictions": list(trace.contradictions), "auxiliary": trace.auxiliary,
              "observations": [], "path": [], "conflict": None,
              "business": {"observed": trace.business or {"status": "unavailable"},
                           "witness": {"status": "unavailable"}},
              "search": {"timeoutSeconds": timeout, "maxObservations": max_observations, "runs": []}}

    def finish():
        report["search"]["seconds"] = round(time.monotonic() - start, 3)
        return report

    try:
        bindings = configuration(config)["constants"]
        resolved = {key: tla_value(value) for key, value in trace.inputs.items()}
        require(set(resolved) == program.inputs.keys()
                and all(bindings.get(key) == {"operator": "=", "value": value}
                        for key, value in resolved.items()), "capture inputs differ from the model configuration")
        require(all(bindings.get(key, {}).get("value") in ("TRUE", "FALSE") for key in program.policies),
                "missing or invalid policy binding")
        settings = {key: bindings[key]["value"] == "TRUE" for key in program.policies}
        require(config.replace("\r\n", "\n") == program.config(settings, trace.inputs),
                "expected a generated configuration with no additional directives")
        require(len(trace.observations) <= max_observations, "observation limit exceeded")
        numbers, allowed, observations, contradictions = prepare(program, source_map, trace)
        report["observations"] = list(observations.values())
        report["contradictions"] = contradictions
        require(trace.complete, "capture does not attest to the required log coverage")
        require(trace.observations, "capture has no model observations")
        require(not report["issues"], "capture has unresolved observations")
        if contradictions:
            report["verdict"] = "INCONSISTENT"
            return finish()
        require(jar is not None, "set TLA2TOOLS or pass --jar")
        module_name = program.metadata["module"]
        with tempfile.TemporaryDirectory(prefix="nomolint-conformance-") as directory:
            work = Path(directory)
            module = work / f"{module_name}.tla"
            module.write_text(monitor(program, allowed, observations, numbers, trace.hidden), encoding="utf-8")
            cfg = work / "Conformance.cfg"
            saved = work / "witness.json"
            constants = config.partition("\nINVARIANTS")[0].splitlines()[1:]
            total = len(observations)

            def search(count, *, diagnostic=False):
                remaining = timeout - (time.monotonic() - start)
                require(remaining > 0, "conformance time limit exceeded")
                goal = list(range(1, count + 1))
                extra_constants = [] if constants else ["CONSTANTS"]
                cfg.write_text("\n".join(["INIT TCInit", "NEXT TCNext", *constants, *extra_constants,
                                         "    tcGoal = " + number_set(goal),
                                         "CHECK_DEADLOCK FALSE", "INVARIANT TypeOK", ""]),
                               encoding="utf-8")
                result = run_tlc(java, jar, module, cfg, witness="TCWitness", trace=saved,
                                 timeout=remaining, diagnostics=True)
                report["search"]["runs"].append({"prefixLength": count,
                                                "purpose": "value_diagnostic" if diagnostic else "conformance",
                                                **result})
                if result["status"] == "witness":
                    require("trace" in result, result.get("traceIssue", "TLC witness is unavailable"))
                    return witness_path(read_json(saved), observations, program, goal)
                require(result["status"] == "unreachable" and result["exhaustive"],
                        " ".join(result.get("messages", [])) or f"TLC ended with {result['status']}")
                return None

            found = search(total)
            if found:
                report["verdict"] = "CONFORMANT"
                path, failures = found
                report["path"] = path
                report["business"]["witness"] = {
                    "status": "violated" if failures else "passed", "violations": failures,
                }
            else:
                report["verdict"] = "INCONSISTENT"
                if diagnose:
                    low, high = 0, total
                    compatible = []
                    while high - low > 1:
                        middle = (low + high) // 2
                        prefix_result = search(middle)
                        if prefix_result:
                            low = middle
                            compatible = prefix_result[0]
                        else:
                            high = middle
                    report["conflict"] = {"prefix": [observations[i]["id"] for i in range(1, high + 1)],
                                          "last": observations[high],
                                          "compatiblePrefixPath": compatible}
                    # Preserve the negative verdict. A separate path with only the
                    # action and order constraints can illustrate the expected values.
                    unvalued = {number: {**obs, "predicates": []} for number, obs in observations.items()}
                    module.write_text(monitor(program, allowed, unvalued, numbers, trace.hidden), encoding="utf-8")
                    comparison = search(high, diagnostic=True)
                    if comparison:
                        report["conflict"]["valueDifferences"] = [
                            {"observation": step["observation"], "action": step["action"], **item}
                            for step in comparison[0] for item in step["comparisons"] if not item["matches"]
                        ]
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as error:
        report["issues"].append(str(error))
    return finish()


def render_markdown(report):
    def value(obj):
        return json.dumps(obj, ensure_ascii=False, sort_keys=True)

    def ref(obj):
        return "`" + value(obj).replace("`", "\\u0060") + "`"

    lines = [f"# Trace Conformance — {report['verdict']}", "", "## Run and model", "",
             f"- Run {ref(report['run'])}", f"- Model {ref(report['model'])}", "",
             "## Business invariants", ""]
    for name, result in report["business"].items():
        lines.append(f"- {name} {ref(result)}")
    lines += ["", "## Search", ""]
    search = report["search"]
    lines.append(f"- {search['seconds']} s of {search['timeoutSeconds']} s")
    for result in search["runs"]:
        lines.append(f"- Prefix {result['prefixLength']}, {result['purpose']}, {result['status']}, {result['seconds']} s, "
                     f"{result.get('distinct', 'unknown')} distinct states")
    lines += ["", "## Observations", ""]
    for obs in report["observations"]:
        events = [event.get("ref", event) for event in obs["events"]]
        lines.append(f"- {ref(obs['id'])} {ref(events)} → {ref(list(obs['candidates']))}, "
                     f"observed {ref(obs['values'])}, predicates {ref(obs['predicates'])}")
    if report["path"]:
        lines += ["", "## Compatible path", ""]
        for step in report["path"]:
            sources = (step["binding"] or {}).get("sources", [])
            lines.append(f"- {step['state']} {ref(step['action'])} {ref(step['observation'])} "
                         f"{ref(sources)}")
    if report["conflict"]:
        conflict = report["conflict"]
        lines += ["", "## Shortest conflicting prefix for the reported order", "",
                  ref(conflict["prefix"]), "", f"Last observation {ref(conflict['last'])}"]
        if differences := conflict.get("valueDifferences"):
            lines += ["", "### Values on a path that matches the action and order constraints", "",
                      *(f"- {ref(item['observation'])} {ref(item['projection'])}, "
                        f"model {ref(item['modelValue'])}, observed {ref(item['observed'])}" for item in differences)]
    for key in ("contradictions", "issues", "ambiguities"):
        if report[key]:
            lines += ["", f"## {key.title()}", "", *(f"- {ref(issue)}" for issue in report[key])]
    return "\n".join(lines) + "\n"
