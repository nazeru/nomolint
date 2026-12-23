import json
import sys

import pytest

from nomolint.__main__ import main
from nomolint.report import build_report, render_markdown
from nomolint.tlc import inspect_output, trace_digest


TLA = """---- MODULE Probe ----
Step_Send == x' = 1
Step_Lose == x' = 2
Step_Observe == x' = 3
SomeInvariant == x < 3
Live01 == x = 1 ~> x = 0
===="""
CFG = r"""SPECIFICATION Spec
CONSTANTS
  input = 3 \* sample
  text = "literal \* marker"
  policy <- Strategy
INVARIANT SomeInvariant
"""
SUMMARY = ("3 states generated, 3 distinct states found, 0 states left on queue.\n"
           "Finished in 02s at (2026-12-23 15:00:00)\n")
SUCCESS = "Model checking completed. No error has been found.\n"
VIOLATION = "Error: Invariant SomeInvariant is violated.\n"
SOURCE = {"action_id": "service.send", "file": "app/client.py", "function": "send"}
MAPPING = {
    "_metadata": {
        "module": "Probe", "provenance": {"repository": "example/app", "commit": "given-revision"},
        "faultRules": [{"rule": "F1", "budget": 1, "boundaries": ["Cut"]}],
        "variables": {"x": {"owner": "service", "storage": "volatile"}}, "observations": ["x"],
    },
    "Step_Send": {"ir_action": "Send", "owner": "service", "boundary": "send",
                  "atomic_group": None, "sources": [SOURCE]},
    "Step_Lose": {"ir_action": "Lose", "owner": "service", "boundary": "pre_delivery",
                  "abstract": True, "sources": [SOURCE], "rule": "F1", "site": "Cut", "instead_of": "Send"},
    "Step_Observe": {"ir_action": "Observe", "owner": "service", "boundary": "commit",
                     "atomic_group": "Group", "sources": [SOURCE]},
}


def trace(actions=("Step_Lose", "Step_Observe"), loop=None):
    states = [[1, {"x": 1}], [2, {"x": 2}], [3, {"x": 3}]]
    pairs = [(states[0], states[1]), (states[1], states[2])]
    if loop:
        pairs.append((states[2], states[loop["startState"] - 1]))
    edges = [[left, {"name": action}, right] for (left, right), action in zip(pairs, actions, strict=True)]
    return {"counterexample": {"state": states, "action": edges, **({"loop": loop} if loop else {})}}


def test_invariant_with_injection_and_observed_changes():
    run = inspect_output(VIOLATION + SUMMARY, 12)
    report = build_report(run, TLA, CFG, MAPPING, trace())
    assert report["verdict"] == "safety_violation"
    assert report["properties"][0]["definition"] == "SomeInvariant == x < 3"
    assert report["firstInvariantFailure"] == {"property": "SomeInvariant", "state": 3, "transition": 2}
    assert report["configuration"]["constants"] == {
        "input": {"operator": "=", "value": "3"},
        "text": {"operator": "=", "value": r'"literal \* marker"'},
        "policy": {"operator": "<-", "value": "Strategy"},
    }
    assert report["scope"] == "formal_model" and report["applicationViolationProven"] is False
    assert report["provenance"] == MAPPING["_metadata"]["provenance"]
    assert report["faultRules"][0]["budget"] == 1
    dropped, observed = report["trace"]["transitions"]
    assert dropped["binding"]["sources"] == [SOURCE]
    assert dropped["injection"] == {
        "rule": "F1", "site": "Cut", "boundary": "pre_delivery",
        "anchor": {"relation": "instead_of", "ir_action": "Send",
                   "binding": {"status": "mapped", "sources": [SOURCE], "owner": "service",
                               "ir_action": "Send", "boundary": "send", "atomic_group": None}},
    }
    assert observed["binding"]["atomic_group"] == "Group"
    assert observed["changes"] == [{"variable": "x", "owner": "service", "storage": "volatile",
                                    "before": 2, "after": 3, "observation": True}]
    md = render_markdown(report)
    for value in ("SomeInvariant", "app/client.py", "given-revision", "instead of", "observation", "02s"):
        assert value in md


@pytest.mark.parametrize(("kind", "start", "marker"), [
    ("stuttering", 3, "State 4: Stuttering"),
    ("cycle", 2, "Back to state 2: <Step_Send line 2, col 13 to line 2, col 18 of module Probe>"),
])
def test_temporal_prefix_and_closing_edge(kind, start, marker):
    run = inspect_output(f"Error: Temporal property Live01 was violated.\n{marker}\n" + SUMMARY, 13)
    document = trace(("Step_Lose", "Step_Observe", "Step_Send"), run["loop"])
    report = build_report(run, TLA, CFG, MAPPING, document)
    assert report["verdict"] == "live01_violation" and report["firstInvariantFailure"] is None
    data = report["trace"]
    assert data["prefix"]["states"] == list(range(1, start + 1))
    assert data["cycle"]["states"] == list(range(start, 4)) + [start]
    closing = data["transitions"][-1]
    if kind == "stuttering":
        assert closing["kind"] == "stuttering" and closing["action"] is None and closing["changes"] == []
        assert closing["binding"] == {"status": "not_applicable"}
        assert "remains in the same state indefinitely" in render_markdown(report)
    else:
        assert closing["action"] == "Step_Send" and closing["binding"]["status"] == "mapped"
        assert closing["changes"][0]["before"] == 3 and closing["changes"][0]["after"] == 2


def test_unnamed_temporal_violation_and_absent_loop():
    run = inspect_output("Error: Temporal properties were violated.\n" + SUMMARY, 13)
    document = trace(("Step_Lose", "Step_Observe", "Step_Send"), {"kind": "cycle", "startState": 2})
    del document["counterexample"]["loop"]
    report = build_report(run, TLA, CFG + "PROPERTY Live01\n", MAPPING, document)
    assert report["verdict"] == "liveness_violation"
    assert report["properties"] == []
    assert report["trace"]["prefix"]["states"] == [1, 2, 3] and report["trace"]["cycle"] is None
    assert any("no loop marker" in issue for issue in report["issues"])


@pytest.mark.parametrize("mapping, status", [
    (None, "missing"),
    ({"Step_Observe": {"sources": []}}, "missing"),
    ({"Step_Observe": {"sources": [SOURCE, {**SOURCE, "function": "another"}]}}, "ambiguous"),
    ({"_metadata": {"module": "Other"}, **{k: v for k, v in MAPPING.items() if k != "_metadata"}}, "missing"),
])
def test_unavailable_or_ambiguous_sources(mapping, status):
    report = build_report(inspect_output(VIOLATION + SUMMARY, 12), TLA, CFG, mapping, trace())
    assert report["trace"]["transitions"][-1]["binding"]["status"] == status
    assert report["firstInvariantFailure"]["transition"] == 2


def test_source_location_and_artifact_mismatch():
    document = trace()
    document["counterexample"]["action"][1][1]["location"] = {"module": "Probe", "beginLine": 2}
    run = inspect_output(VIOLATION + SUMMARY, 12)
    report = build_report(run, TLA, CFG, MAPPING, document)
    assert report["trace"]["transitions"][-1]["binding"]["status"] == "missing"
    assert report["trace"]["transitions"][-1]["tlaLocation"]["beginLine"] == 2
    run["configSha256"] = "different"
    report = build_report(run, TLA, CFG, MAPPING, document)
    assert report["trace"] is None and report["firstInvariantFailure"] is None
    assert any("config content differs" in issue for issue in report["issues"])
    del run["configSha256"]
    run["traceSha256"] = trace_digest(trace())
    report = build_report(run, TLA, CFG, MAPPING, document)
    assert report["trace"] is None
    assert any("trace differs" in issue for issue in report["issues"])


@pytest.mark.parametrize(("output", "code", "verdict"), [
    (SUCCESS + SUMMARY, 0, "passed"),
    ("Error: Deadlock reached.\n" + SUMMARY, 11, "structural_deadlock"),
    ("Error: Invariant WorkAvailable is violated.\n" + SUMMARY, 12, "work_unavailable"),
    (VIOLATION * 2 + SUCCESS + SUMMARY, 0, "safety_violation"),
    ("Error: Parsing or semantic analysis failed.\n", 150, "error"),
    (VIOLATION + SUMMARY.splitlines()[0], 0, "incomplete"),
    ("", None, "incomplete"),
])
def test_verdicts(output, code, verdict):
    run = inspect_output(output, code)
    report = build_report(run, TLA, CFG)
    assert report["verdict"] == verdict
    assert report["firstInvariantFailure"] is None
    assert render_markdown(report)
    if output.startswith(VIOLATION):
        assert report["properties"][0]["name"] == "SomeInvariant"
        assert run["distinct"] == 3
    if verdict in ("error", "incomplete"):
        assert run["messages"] and run["exhaustive"] is False


def test_initial_invariant_violation():
    run = inspect_output("Error: Invariant SomeInvariant is violated by the initial state:\n" + SUMMARY, 12)
    report = build_report(run, TLA, CFG, MAPPING, {"counterexample": {"state": [[1, {"x": 3}]]}})
    assert report["firstInvariantFailure"] == {"property": "SomeInvariant", "state": 1, "transition": None}
    assert report["trace"]["transitions"] == []
    assert "initial state 1" in render_markdown(report)


def test_exhaustive_check_does_not_assign_first_failure():
    run = inspect_output(VIOLATION + SUCCESS + SUMMARY, 0)
    run["args"] = ["-continue", "Probe.tla"]
    report = build_report(run, TLA, CFG, MAPPING, trace())
    assert report["tlc"]["exhaustive"]
    assert report["firstInvariantFailure"] is None


def test_interrupted_check_retains_progress():
    run = inspect_output(
        "Progress(7) at 2026-12-23 15:00:00: 2\u202f000 states generated (2000 s/min), "
        "1,000 distinct states found (1000 ds/min), 17 states left on queue.\n",
        None, interrupted="TLC exceeded 1 s.")
    report = build_report(run, TLA, CFG)
    assert report["verdict"] == "incomplete"
    assert (run["generated"], run["distinct"], run["queued"]) == (2000, 1000, 17)
    assert "last progress update" in render_markdown(report)


def test_report_cli_without_java(tmp_path, monkeypatch):
    module, config, result, log, out = [tmp_path / name for name in
                                        ("Probe.tla", "Probe.cfg", "result.json", "tlc.log", "report")]
    module.write_text(TLA)
    config.write_text(CFG)
    (tmp_path / "actual.trace.json").write_text(json.dumps(trace()))
    run = inspect_output(VIOLATION + SUMMARY, 12)
    run["trace"] = "actual.trace.json"
    result.write_text(json.dumps(run))
    monkeypatch.setattr(sys, "argv", ["nomolint", "report", str(module), str(config),
                                      "--result", str(result), "--out", str(out)])
    main()
    report = json.loads(out.with_suffix(".json").read_bytes())
    assert report["firstInvariantFailure"]["state"] == 3
    assert report["trace"]["transitions"][0]["binding"]["status"] == "missing"
    assert "Safety invariant violation" in out.with_suffix(".md").read_text(encoding="utf-8")
    log.write_text("TLC2\nChecking...\n")
    monkeypatch.setattr(sys, "argv", ["nomolint", "report", str(module), str(config),
                                      "--log", str(log), "--out", str(out)])
    main()
    assert json.loads(out.with_suffix(".json").read_bytes())["verdict"] == "incomplete"
