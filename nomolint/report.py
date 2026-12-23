"""Build model diagnostics from a TLC verdict, trace and generated artifacts."""
import json
import re
from hashlib import sha256

from .faults import RULES
from .tlc import trace_digest


def configuration(text):
    """Read the directives and single-line bindings emitted by Program.config."""
    options = dict(specification=None, constants={}, invariants=[], properties=[])
    directives = {
        "SPECIFICATION", "INIT", "NEXT", "CONSTANT", "CONSTANTS", "INVARIANT", "INVARIANTS",
        "PROPERTY", "PROPERTIES", "SYMMETRY", "VIEW", "ALIAS", "POSTCONDITION",
        "CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT", "ACTION_CONSTRAINTS", "CHECK_DEADLOCK",
    }
    section = None
    for line in text.splitlines():
        # Keep comment markers inside quoted values.
        line = re.match(r'("(?:\\.|[^"\\])*"|[^"\\]|\\(?!\*))*', line)[0].strip()
        if not line:
            continue
        directive, *rest = line.split(maxsplit=1)
        if directive in directives:
            section, line = directive, rest[0] if rest else ""
        if section == "SPECIFICATION" and line:
            options["specification"] = line
        elif section in ("INVARIANT", "INVARIANTS"):
            options["invariants"].extend(line.split())
        elif section in ("PROPERTY", "PROPERTIES"):
            options["properties"].extend(line.split())
        elif section in ("CONSTANT", "CONSTANTS"):
            if binding := re.fullmatch(r"(\w+)\s*(=|<-)\s*(.+)", line):
                name, op, value = binding.groups()
                options["constants"][name] = {"operator": op, "value": value}
        elif section == "CHECK_DEADLOCK" and line:
            options["checkDeadlock"] = line
    return options


def property_kind(name, status, temporal):
    if status == "witness":
        return "reachability_witness"
    if name == "Deadlock" and status == "deadlock":
        return "structural_deadlock"
    if name in temporal:
        return "live01_violation" if name == "Live01" else "liveness_violation"
    if name == "WorkAvailable":
        return "work_unavailable"
    return "safety_violation"


def source_binding(entry):
    sources = entry.get("sources", [])
    if len(sources) > 1:
        status = "ambiguous"
    elif sources and sources[0].get("file") and sources[0].get("function"):
        status = "mapped"
    elif sources and sources[0].get("origin") == "synthetic":
        status = "synthetic"
    else:
        status = "missing"
    return {"status": status, "sources": sources, **{
        k: entry[k] for k in ("owner", "boundary", "ir_action", "atomic_group", "abstract")
        if k in entry
    }}


class SourceMap:
    def __init__(self, document, module, tla, issues):
        self.module = module
        self.metadata = {}
        self.entries = {}
        self.by_action = {}
        self.spans = {}
        lines = tla.splitlines()
        operators = [(i, name[1]) for i, line in enumerate(lines, 1)
                     if (name := re.match(r"^(\w+)\s*(?:\([^)]*\)\s*)?==", line))]
        for (start, name), (end, _) in zip(operators, operators[1:] + [(len(lines) + 1, "")]):
            self.spans[name] = (start, end)
        if document is None:
            issues.append("Source map is unavailable.")
            return
        metadata = document.get("_metadata", {})
        digest = sha256(tla.encode()).hexdigest()
        if (metadata.get("module", module) != module
                or metadata.get("moduleSha256", digest) != digest):
            issues.append("Source map identifies a different generated module or revision.")
            return
        self.metadata = metadata
        self.entries = {name: entry for name, entry in document.items()
                        if name in self.spans and isinstance(entry, dict) and name != "_metadata"}
        for entry in self.entries.values():
            if action := entry.get("ir_action"):
                self.by_action.setdefault(action, []).append(entry)

    def binding(self, action):
        name = action.get("name")
        entry = self.entries.get(name)
        if entry is None:
            return {"status": "missing", "reason": "No source map entry for the TLC action."}
        location = action.get("location") or {}
        start, end = self.spans[name]
        line = location.get("beginLine")
        if (location.get("module", self.module) != self.module
                or (line is not None and not start <= line < end)):
            return {"status": "missing", "reason": "TLC action location disagrees with the generated module."}
        return source_binding(entry)

    def injection(self, action):
        entry = self.entries.get(action, {})
        if "rule" not in entry:
            return None
        injection = {"rule": entry["rule"], "boundary": entry["boundary"]}
        if "site" in entry:
            injection["site"] = entry["site"]
        for relation in ("instead_of", "after"):
            if target := entry.get(relation):
                matches = self.by_action.get(target, [])
                injection["anchor"] = {
                    "relation": relation, "ir_action": target,
                    "binding": source_binding(matches[0]) if len(matches) == 1 else
                    {"status": "ambiguous" if matches else "missing"},
                }
        return injection


def fault_plan(source, tla):
    if "faultRules" in source.metadata:
        return source.metadata["faultRules"]
    inferred = []
    known = False
    for rule, (counter, limit, _) in RULES.items():
        if budget := re.search(rf"^{limit}\s*==\s*(\d+)\s*$", tla, re.M):
            known = True
            if int(budget[1]) == 0:
                continue
            sites = [site for entry in source.entries.values() if entry.get("rule") == rule
                     if (site := entry.get("site") or entry.get("after") or entry.get("instead_of"))]
            inferred.append(dict(rule=rule, budget=int(budget[1]), counter=counter, limit=limit,
                                 boundaries=sites or None))
    return inferred if known else None


def delta(before, after, variables, observations):
    changes = []
    for name in sorted(before.keys() | after.keys()):
        values = {}
        if name in before:
            values["before"] = before[name]
        if name in after:
            values["after"] = after[name]
        if len(values) == 2 and (json.dumps(values["before"], sort_keys=True)
                                 == json.dumps(values["after"], sort_keys=True)):
            continue
        changes.append({"variable": name, **variables.get(name, {}), **values,
                        "observation": name in observations})
    return changes


def counterexample(document, reported_loop, source, temporal, issues):
    trace = document["counterexample"]
    states = dict(trace["state"])
    indices = list(states)
    if (not indices or indices != list(range(1, len(trace["state"]) + 1))
            or any(not isinstance(values, dict) for values in states.values())):
        raise ValueError("expected consecutive numbered TLC states")
    loop = trace.get("loop") or reported_loop
    if trace.get("loop") and reported_loop and trace["loop"] != reported_loop:
        raise ValueError("TLC result and trace disagree on the loop marker")
    if loop:
        kind, start = loop["kind"], loop["startState"]
        if (start not in states or kind not in ("stuttering", "cycle")
                or (kind == "stuttering" and start != indices[-1])):
            raise ValueError("invalid TLC loop marker")
    elif temporal:
        issues.append("The TLC temporal trace has no loop marker. Only the recorded prefix is available.")
    pairs = list(zip(indices, indices[1:]))
    if loop:
        pairs.append((indices[-1], loop["startState"]))
    actions = {}
    expected = set(pairs)
    for left, action, right in trace.get("action", []):
        pair = (left[0], right[0])
        if loop and loop["kind"] == "stuttering" and pair == pairs[-1]:
            continue  # TLC may copy the preceding action onto the stuttering edge.
        if temporal and not loop and pair[0] == indices[-1] and pair[1] in states:
            continue  # The last edge has no confirmed interpretation without a marker.
        if pair not in expected or left[1] != states[pair[0]] or right[1] != states[pair[1]]:
            raise ValueError("TLC action endpoints disagree with the state sequence")
        actions.setdefault(pair, []).append(action)
    variables = source.metadata.get("variables", {})
    observations = source.metadata.get("observations", [])
    transitions = []
    for n, (left, right) in enumerate(pairs, 1):
        stuttering = loop and loop["kind"] == "stuttering" and n == len(pairs)
        candidates = actions.get((left, right), [])
        action = candidates[0] if len(candidates) == 1 else {}
        if stuttering:
            binding = {"status": "not_applicable"}
        elif len(candidates) > 1:
            binding = {"status": "ambiguous", "reason": "Multiple TLC action records for this edge."}
        elif not candidates:
            binding = {"status": "missing", "reason": "TLC did not provide an action for this edge."}
        else:
            binding = source.binding(action)
        step = {
            "index": n, "fromState": left, "toState": right,
            "kind": "stuttering" if stuttering else "action", "action": action.get("name"),
            "binding": binding, "changes": delta(states[left], states[right], variables, observations),
        }
        if action.get("location"):
            step["tlaLocation"] = action["location"]
        if binding["status"] != "not_applicable" and not binding.get("reason"):
            if injection := source.injection(step["action"]):
                step["injection"] = injection
        transitions.append(step)
    result = {"initialState": {"number": 1, "values": states[1]}, "lastState": indices[-1],
              "transitions": transitions}
    last = states[indices[-1]]
    result["lastDurableValues"] = [
        {"variable": name, "owner": variables[name].get("owner"), "value": last[name]}
        for name in sorted(last) if variables.get(name, {}).get("storage") == "durable"
    ]
    if loop or temporal:
        split = indices.index(loop["startState"]) if loop else len(pairs)
        result["prefix"] = {"states": indices[:split + 1], "transitions": list(range(1, split + 1))}
        result["cycle"] = ({"kind": loop["kind"], "states": indices[split:] + [loop["startState"]],
                            "transitions": list(range(split + 1, len(pairs) + 1))} if loop else None)
    return result


def build_report(result, tla, cfg, source_map=None, trace=None, *, artifacts=None, issues=()):
    """Interpret one TLC run. Transition and state numbers are local to its trace."""
    issues = list(issues)
    module = re.search(r"^----\s+MODULE\s+(\w+)\s+----", tla, re.M)
    module = module[1] if module else None
    config = configuration(cfg)
    source = SourceMap(source_map, module, tla, issues)
    status = result["status"]
    temporal = result.get("temporalProperties", config["properties"] if status == "liveness_violation" else [])
    if status == "liveness_violation" and "temporalProperties" not in result:
        temporal = temporal or list(result["reports"])
    properties = [{"name": name, "kind": property_kind(name, status, temporal), "reports": count}
                  for name, count in result["reports"].items()]
    lines = tla.splitlines()
    for prop in properties:
        if prop["kind"] != "structural_deadlock" and prop["name"] in source.spans:
            begin, end = source.spans[prop["name"]]
            definition = "\n".join(line for line in lines[begin - 1:end - 1] if line != "====")
            prop["definition"] = definition.rstrip()
    kinds = {p["kind"] for p in properties}
    if status in ("error", "incomplete", "passed", "unreachable"):
        verdict = status
    elif len(kinds) == 1:
        verdict = kinds.pop()
    elif len(kinds) > 1:
        verdict = "multiple_violations"
    else:
        verdict = status
    args = result.get("args", [])
    artifacts = artifacts or {}
    compatible = True
    if result.get("traceIssue"):
        issues.append(result["traceIssue"])
    data = None
    names = {"module": args[-1] if args else None}
    if "-config" in args:
        names["config"] = args[args.index("-config") + 1]
    for label, text in (("module", tla), ("config", cfg)):
        digest = sha256(text.encode()).hexdigest()
        if result.get(label + "Sha256", digest) != digest:
            issues.append(f"The supplied {label} content differs from the TLC run.")
            compatible = False
        elif label + "Sha256" not in result and names.get(label) and artifacts.get(label):
            if names[label] != artifacts[label]:
                issues.append(f"The supplied {label} filename differs from the TLC run.")
                compatible = False
    if not compatible:
        for prop in properties:
            prop.pop("definition", None)
    if trace is not None and "traceSha256" in result and trace_digest(trace) != result["traceSha256"]:
        issues.append("The supplied trace differs from the trace recorded by the TLC run.")
        compatible = False
    has_findings = properties or status == "liveness_violation"
    if trace is not None and compatible and has_findings:
        try:
            data = counterexample(trace, result.get("loop"), source, status == "liveness_violation", issues)
        except (KeyError, ValueError, TypeError, IndexError) as error:
            issues.append(f"Could not interpret the TLC trace: {error}")
    elif trace is None and has_findings:
        issues.append("No TLC trace is available. A first-error run with a JSON trace can locate the violation.")
    elif trace is not None and not has_findings:
        issues.append("The supplied trace has no matching findings in this TLC result.")

    first = None
    if data and verdict in ("safety_violation", "work_unavailable"):
        if (len(properties) == 1 and properties[0]["reports"] == 1
                and "-continue" not in args and "cycle" not in data
                and (result.get("trace") or not result.get("exhaustive"))):
            first = {"property": properties[0]["name"], "state": data["lastState"],
                     "transition": len(data["transitions"]) or None}
        else:
            issues.append("The TLC result does not identify a unique first invariant failure along this trace.")
    return {
        "version": 1, "scope": "formal_model", "applicationViolationProven": False,
        "module": module, "artifacts": artifacts, "configuration": config,
        "provenance": source.metadata.get("provenance", {}),
        "faultRules": fault_plan(source, tla),
        "observationVariables": source.metadata.get("observations"),
        "verdict": verdict, "properties": properties, "tlc": result, "trace": data,
        "firstInvariantFailure": first, "issues": issues,
    }


VERDICTS = {
    "passed": "Passed", "safety_violation": "Safety invariant violation",
    "work_unavailable": "WorkAvailable violation", "live01_violation": "LIVE-01 violation",
    "liveness_violation": "Liveness violation", "structural_deadlock": "Structural deadlock",
    "multiple_violations": "Multiple violations", "reachability_witness": "Reachability witness",
    "unreachable": "Reachability target not found", "error": "TLC error", "incomplete": "Incomplete check",
}


def code(value):
    value = str(value).replace("\n", r"\n").replace("\r", r"\r")
    tick = chr(96)
    fence = tick * (max((len(run) for run in re.findall(tick + "+", value)), default=0) + 1)
    if value.startswith(tick) or value.endswith(tick) or value != value.strip():
        value = f" {value} "
    return f"{fence}{value}{fence}"


def show_value(value):
    return code(json.dumps(value, ensure_ascii=False, sort_keys=True))


def binding_text(binding):
    fields = [binding["status"]]
    for key, label in (("owner", "participant"), ("boundary", "boundary"),
                       ("atomic_group", "atomic group")):
        if binding.get(key):
            fields.append(f"{label} {code(binding[key])}")
    for source in binding.get("sources", []):
        origin = [source[key] for key in ("action_id", "file", "function", "origin") if source.get(key)]
        fields.append(" · ".join(map(code, origin)))
    if binding.get("reason"):
        fields.append(binding["reason"])
    return ". ".join(fields)


def change_text(change):
    labels = [change[key] for key in ("owner", "storage") if key in change]
    if change["observation"]:
        labels.append("observation")
    before, after = (show_value(change[key]) if key in change else "absent" for key in ("before", "after"))
    suffix = f" ({', '.join(labels)})" if labels else ""
    return f"{code(change['variable'])}{suffix} {before} → {after}"


def render_markdown(report):
    result = report["tlc"]
    verdict = VERDICTS[report["verdict"]]
    lines = ["# Nomolint diagnostic report", "", f"**{verdict}**",
             "", "This report describes a formal model. Source mappings identify code associated with "
             "model actions. Establishing a violation in the application requires runtime evidence."]
    if report["properties"]:
        lines.append("")
    for prop in report["properties"]:
        lines.append(f"- {code(prop['name'])} · {VERDICTS[prop['kind']]} · {prop['reports']} TLC report(s)")
        if definition := prop.get("definition"):
            lines.append(f"  - TLA+ {code(' '.join(definition.splitlines()))}")
    lines += ["", "## Check", ""]
    fields = {
        "Module": report["module"],
        "Model file": report["artifacts"].get("module"),
        "Configuration file": report["artifacts"].get("config"),
        "Trace file": report["artifacts"].get("trace"),
        "Source map file": report["artifacts"].get("map"),
        "Specification": report["configuration"]["specification"],
        "TLC": result.get("tlc"), "Exit code": result.get("exitCode"),
        "Generated states": result.get("generated"), "Distinct states": result.get("distinct"),
        "States left on queue": result.get("queued"),
        "Exhaustive": "yes" if result.get("exhaustive") else "no",
        "Wall time (seconds)": result.get("seconds"), "TLC elapsed": result.get("tlcElapsed"),
        **{k.capitalize(): v for k, v in report["provenance"].items()},
    }
    lines.extend(f"- {label} {code(value)}" for label, value in fields.items() if value is not None)
    if result.get("statistics") == "progress":
        lines.append("- State counts are from the last progress update.")
    for key, label in (("invariants", "Configured invariants"), ("properties", "Configured temporal properties")):
        if names := report["configuration"][key]:
            lines.append(f"- {label} {', '.join(map(code, names))}")
    if constants := report["configuration"]["constants"]:
        lines += ["", "### Model parameters", ""]
        lines.extend(f"- {code(name)} {binding['operator']} {code(binding['value'])}"
                     for name, binding in constants.items())
    lines += ["", "### Fault rules", ""]
    rules = report["faultRules"]
    if rules is None:
        lines.append("Fault plan metadata is unavailable.")
    elif not rules:
        lines.append("The generated model has no enabled fault rules.")
    else:
        for rule in rules:
            sites = ", ".join(map(code, rule["boundaries"])) if rule.get("boundaries") else "unspecified sites"
            lines.append(f"- {code(rule['rule'])} with budget {rule['budget']} at {sites}")
    if trace := report["trace"]:
        lines += ["", "## Witness" if report["verdict"] == "reachability_witness" else "## Counterexample", ""]
        if failure := report["firstInvariantFailure"]:
            state = failure["state"]
            position = (f"transition {failure['transition']} into state {state}"
                        if failure["transition"] else f"initial state {state}")
            lines.append(f"First failure of {code(failure['property'])} at {position}.")
        if trace.get("prefix"):
            lines.append("Prefix states " + " → ".join(map(str, trace["prefix"]["states"])) + ".")
        cycle = trace.get("cycle")
        if cycle:
            lines.append("\nCycle states " + " → ".join(map(str, cycle["states"])) + f" ({cycle['kind']}).")
        initial = trace["initialState"]["values"]
        initial_observations = [f"{code(name)} = {show_value(initial[name])}"
                                for name in report["observationVariables"] or [] if name in initial]
        if initial_observations:
            lines += ["", "Initial observations " + ", ".join(initial_observations) + "."]
        injections = [f"step {step['index']} {code(step['action'])} ({code(step['injection']['rule'])})"
                      for step in trace["transitions"] if "injection" in step]
        if injections:
            lines += ["", "Generated fault-rule transitions · " + ", ".join(injections) + "."]
        if durable := trace["lastDurableValues"]:
            lines += ["", f"### Durable values at state {trace['lastState']}", ""]
            lines.extend(f"- {code(item['variable'])} ({item['owner']}) = {show_value(item['value'])}"
                         for item in durable)
        if not trace["transitions"]:
            lines += [f"- {code(name)} = {show_value(value)}" for name, value in sorted(initial.items())]
        for step in trace["transitions"]:
            left, right, n = step["fromState"], step["toState"], step["index"]
            label = ("Stuttering" if step["kind"] == "stuttering" else
                     code(step["action"]) if step["action"] else "Action unavailable")
            lines += ["", f"### {n}. State {left} → {right} · {label}", ""]
            if step["kind"] == "stuttering":
                lines.append("The model remains in the same state indefinitely.")
                continue
            lines.append(f"- Source mapping · {binding_text(step['binding'])}")
            if injection := step.get("injection"):
                site = f" at {code(injection['site'])}" if "site" in injection else ""
                lines.append(f"- Generated transition by rule {code(injection['rule'])}{site}")
                if anchor := injection.get("anchor"):
                    relation = anchor["relation"].replace("_", " ")
                    lines.append(f"- Injection point {relation} {code(anchor['ir_action'])} · "
                                 f"{binding_text(anchor['binding'])}")
                if report["observationVariables"] and not any(c["observation"] for c in step["changes"]):
                    lines.append("- Participant observations are unchanged at this step.")
            if step["changes"]:
                lines.extend(f"- {change_text(change)}" for change in step["changes"])
            else:
                lines.append("- Model variables are unchanged.")
    messages = [*result.get("messages", []), *report["issues"]]
    if messages:
        lines += ["", "## Diagnostics", "", *(f"- {message}" for message in messages)]
    return "\n".join(lines) + "\n"
