"""Check progress independently of the archived expected outcomes."""
import json
import os
from pathlib import Path

import pytest

from nomolint.__main__ import read_inputs
from nomolint.compiler import compile_model
from nomolint.ir import Action, CombinedPlan, CrashSite, FaultPlan, Progress, RequestSite
from nomolint.tlc import run_tlc

pytestmark = pytest.mark.skipif("TLA2TOOLS" not in os.environ, reason="set TLA2TOOLS for live TLC")
MODEL = Path(__file__).resolve().parents[2] / "model"


def run(tmp_path, program, bindings, mode, witness=None):
    module = tmp_path / "Probe.tla"
    config = tmp_path / "Probe.cfg"
    trace = tmp_path / "trace.json"
    module.write_text(program.tla)
    config.write_text(program.config(bindings, mode=mode))
    result = run_tlc(os.getenv("TLC_JAVA", "java"), Path(os.environ["TLA2TOOLS"]),
                     module, config, witness=witness, trace=trace)
    return result, json.loads(trace.read_bytes())["counterexample"] if "trace" in result else None


def test_real_deadlock_without_poll(tmp_path):
    model, checks, suite = read_inputs(MODEL / "ir")
    del model.actions["EmptyPoll"]
    program = compile_model(model, checks, suite.plans["RequestLoss"], "Probe")
    result, trace = run(tmp_path, program, suite.variants["V2"], "safety")
    assert result["status"] == "deadlock" and result["exitCode"] == 11
    assert trace["state"][-1][1]["reserveIntent"] == "CLAIMED"


def test_cycle_with_enabled_local_work(tmp_path):
    model, checks, suite = read_inputs(MODEL / "ir")
    model.actions["Spin"] = Action(
        owner="order", boundary="local", sources=[{"action_id": "busy.loop", "origin": "synthetic"}],
        guards=[["=", "$reserveIntent", "CLAIMED"],
                ["or", ["=", "$worker", "timedOut"], ["=", "$worker", "idle"]]],
        updates={"worker": ["if", ["=", "$worker", "idle"], "timedOut", "idle"]},
    )
    program = compile_model(model, checks, suite.plans["RequestLoss"], "Probe")
    settings = suite.variants["V2"]
    assert run(tmp_path, program, settings, "work")[0]["status"] == "passed"
    result, trace = run(tmp_path, program, settings, "live")
    assert result["status"] == "liveness_violation"
    assert trace["loop"]["kind"] == "cycle"
    assert trace["loop"]["startState"] in dict(trace["state"])


def test_independent_rules_without_outbox(tmp_path):
    model, checks, suite = read_inputs(MODEL / "license/ir")
    model.sites["Request"] = RequestSite(
        kind="pre_delivery", action="RequestSeat", hook=model.actions["RequestSeat"].sources[0],
        pc="caller", exchange="pending", timeout="Timeout", suppressed="lost",
    )
    model.sites["Decision"] = CrashSite(
        kind="post_commit", action="AllocateSeat", hook=model.actions["AllocateSeat"].sources[0],
    )
    plan = CombinedPlan(rules=[FaultPlan(rule="F1", boundaries=["Request"], budget=1),
                               FaultPlan(rule="F3", boundaries=["Decision"], budget=1)])
    checks.progress = Progress(created=True, terminal=["=", "$business.access", "GRANTED"])
    checks.witnesses["Recovered"] = ["and", checks.progress.terminal,
                                     ["=", "$requestsLeft", 0], ["=", "$crashesLeft", 0]]
    program = compile_model(model, checks, plan, "Probe")
    settings = suite.variants["Replay"]
    result, trace = run(tmp_path, program, settings, "safety", "Unreachable_Recovered")
    assert result["status"] == "witness"
    assert len(trace["state"][-1][1]["assignments"]) == 1
    assert run(tmp_path, program, settings, "live")[0]["status"] == "passed"
