"""Run TLC on a different F2 boundary from the four reference runs."""
import json
import os
from pathlib import Path

import pytest

from nomolint.__main__ import read_inputs
from nomolint.compiler import compile_model
from nomolint.ir import FaultPlan
from nomolint.tlc import run_tlc


@pytest.mark.skipif("TLA2TOOLS" not in os.environ, reason="set TLA2TOOLS for live TLC")
def test_reserve_response_loss(tmp_path):
    model, checks, suite = read_inputs(Path(__file__).resolve().parents[2] / "model/ir")
    checks.witnesses["ReserveRecovery"] = [
        "and", ["=", "$business.status", "CONFIRMED"], ["=", "$lossesLeft", 0],
        ["=", "$business.stock", 8], ["=", ["len", "$business.charges"], 1],
    ]
    plan = FaultPlan(rule="F2", budget=1, boundaries=["CommitReserve"])
    module = tmp_path / "ReserveLoss.tla"
    cfg, trace = tmp_path / "ReserveLoss.cfg", tmp_path / "trace.json"
    program = compile_model(model, checks, plan, module.stem)
    module.write_text(program.tla)
    cfg.write_text(program.config(suite.variants["V3"]))
    result = run_tlc(os.getenv("TLC_JAVA", "java"), Path(os.environ["TLA2TOOLS"]),
                     module, cfg, witness="Unreachable_ReserveRecovery", trace=trace)
    assert result["status"] == "witness"
    actions = [edge[1]["name"] for edge in json.loads(trace.read_bytes())["counterexample"]["action"]]
    assert "Step_DropAfterCommitReserve" in actions and "Step_ReplayReserve" in actions
    assert actions.count("Step_CommitReserve") == actions.count("Step_CommitCharge") == 1
