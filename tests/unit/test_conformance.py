import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from nomolint.__main__ import read_inputs
from nomolint.compiler import compile_model
from nomolint.conformance import Observation, Trace, check
from nomolint.conformance_bench import Capture
from nomolint.tlc import run_tlc


ROOT = Path(__file__).resolve().parents[2]


def license_model():
    model, checks, suite = read_inputs(ROOT / "model/license/ir")
    program = compile_model(model, checks, suite.plans["AckLoss"], "GeneratedAckLoss")
    return program, program.config(suite.variants["Replay"]), {"_metadata": program.metadata, **program.mapping}


def license_prefix():
    def obs(id, action, source, after, values):
        return Observation(id=id, action_id=source, actions=[f"Step_{action}"], after=after,
                           values=values, events=[{"ref": id}])

    return Trace(version=1, run="sample", saga="grant:17", implementation="Replay", inputs={}, complete=True,
                 observations=[
                     obs("allocation", "AllocateSeat", "allocator.allocate", ["receive"],
                         {"after.assignments.length": 1}),
                     obs("request", "RequestSeat", "access.request", [], {"after.request.attempt": 1}),
                     obs("receive", "TakeRequest", "allocator.receive", ["request"], {}),
                 ])


def test_missing_map_and_causal_cycle_have_distinct_verdicts():
    program, cfg, source = license_model()
    trace = license_prefix()
    trace.observations[1].after = ["allocation"]
    missing = check(program, cfg, trace, None, java="unused", jar=None)
    assert missing["verdict"] == "INCONCLUSIVE"
    assert "Source map" in missing["issues"][0]
    for _ in range(2):
        cycle = check(program, cfg, trace, source, java="unused", jar=None)
        assert cycle["verdict"] == "INCONSISTENT"
        assert [item["issue"] for item in cycle["contradictions"]] == ["causal cycle"]
        assert cycle["search"]["runs"] == []


@pytest.mark.parametrize("output", ["TLC2 test\n", b"TLC2 test\n"])
def test_tlc_preserves_timeout_verdict_with_text_or_bytes(tmp_path, monkeypatch, output):
    module = tmp_path / "Example.tla"
    cfg = tmp_path / "Example.cfg"
    module.write_text("---- MODULE Example ----\n====\n")
    cfg.write_text("")

    def expire(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"], output=output)

    monkeypatch.setattr(subprocess, "run", expire)
    result = run_tlc("unused", tmp_path / "unused.jar", module, cfg, timeout=0.2, diagnostics=True)
    assert result["status"] == "incomplete"
    assert result["messages"] == ["TLC exceeded 0.2 s."]
    assert result["tlc"] == "TLC2 test"


def test_order_capture_distinguishes_commit_hook_from_unterminated_transaction(tmp_path):
    source = ROOT / "docs/audit/evidence/scenarios/18-atomic-outbox"
    for file in source.glob("*.jsonl"):
        shutil.copyfile(file, tmp_path / file.name)
    path = tmp_path / "observations.json"
    manifest = json.loads((source / path.name).read_bytes())
    manifest.update(capture_version=1, complete=True, quiescent=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    trace = Capture(tmp_path).normalize(model_order_restart=True)
    assert trace.missing == []
    inferred, = [obs for obs in trace.observations if obs.events[0].get("derivedFrom")]
    assert inferred.actions == ["Step_CreateOrder", "Step_CreateWithoutIntent"]
    assert inferred.values["after.reserveIntent"] == "READY"
    assert "after.status" not in inferred.values
    crash, = [obs for obs in trace.observations if obs.actions == ["Step_CrashAfterCreation"]]
    assert inferred.id in crash.after
    order = tmp_path / "order.jsonl"
    before_hook = order.read_text(encoding="utf-8").splitlines()
    index = next(i for i, row in enumerate(before_hook) if "after_commit" in row)
    order.write_text("\n".join(before_hook[:index]) + "\n", encoding="utf-8")
    trace = Capture(tmp_path).normalize(model_order_restart=True)
    assert any("Commit outcome is unknown" in message for message in trace.missing)
    assert not any(obs.events[0].get("derivedFrom") for obs in trace.observations)


@pytest.mark.skipif("TLA2TOOLS" not in os.environ, reason="set TLA2TOOLS for live TLC")
@pytest.mark.parametrize("length, verdict", [(1, "CONFORMANT"), (2, "INCONSISTENT")])
def test_tlc_matches_nonterminal_trace_outside_order_domain(length, verdict):
    program, cfg, source_map = license_model()
    trace = license_prefix()
    trace.observations[0].values["after.assignments.length"] = length
    report = check(program, cfg, trace, source_map,
                   java=os.getenv("TLC_JAVA", "java"), jar=Path(os.environ["TLA2TOOLS"]))
    assert report["verdict"] == verdict
    if length == 1:
        assert [step["observation"] for step in report["path"]] == [None, "request", "receive", "allocation"]
        assert report["business"]["witness"]["status"] == "passed"
    else:
        assert report["conflict"]["prefix"] == ["request", "receive", "allocation"]
        assert report["conflict"]["last"]["values"] == {"after.assignments.length": 2}
        assert report["conflict"]["valueDifferences"] == [{
            "observation": "allocation", "action": "Step_AllocateSeat", "projection": "after.assignments.length",
            "modelValue": 1, "observed": 2, "matches": False,
        }]
        assert report["search"]["runs"][0]["exhaustive"]
