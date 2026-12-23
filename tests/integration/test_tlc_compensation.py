"""Exercise the real checker on mutations and extra paths outside the archived suite."""
import json
import os
from pathlib import Path

import pytest

from nomolint.__main__ import read_inputs
from nomolint.compiler import compile_model
from nomolint.tlc import run_tlc

pytestmark = pytest.mark.skipif("TLA2TOOLS" not in os.environ, reason="set TLA2TOOLS for live TLC")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def inputs():
    return read_inputs(ROOT / "model/ir")


def check(tmp_path, inputs, variant, plan, bindings, witness=None):
    model, checks, suite = inputs
    module, config, trace = (tmp_path / name for name in ("Probe.tla", "Probe.cfg", "trace.json"))
    program = compile_model(model, checks, suite.plans[plan], module.stem)
    module.write_text(program.tla)
    config.write_text(program.config(suite.variants[variant], bindings))
    result = run_tlc(os.getenv("TLC_JAVA", "java"), Path(os.environ["TLA2TOOLS"]), module, config,
                     keep_going=not witness, witness=witness, trace=trace if witness else None)
    if witness:
        assert result["status"] == "witness"
        return json.loads(trace.read_bytes())["counterexample"]
    assert result["exhaustive"]
    return set(result["reports"])


def test_right_total_wrong_link(tmp_path, inputs):
    # A full refund credited against a nonexistent debit must leave the real debit open.
    inputs[0].actions["CommitRefund"].updates["refunds"][2][-1]["chargeEffectId"] = 99
    assert check(tmp_path, inputs, "V8", "NoFault", {"rejectConfirmation": True}) == {
        "Check_RefundLink", "Check_CompensationConsistency"
    }


@pytest.mark.parametrize("first", ["NoDoubleRefund", "RefundLink"])
def test_excess_refund_even_with_conserved_balance(tmp_path, inputs, first):
    # TLC can report just the first failing invariant per state with -continue.
    # Exercise both checks first, retaining all other predicates in the configuration.
    checks = inputs[1]
    checks.invariants = {first: checks.invariants[first], **checks.invariants}
    updates = inputs[0].actions["CommitRefund"].updates
    updates["refunds"][2][-1]["amount"] = ["+", "$debit.amount", 1]
    updates["balance"] = ["+", updates["balance"], 1]
    assert "Check_" + first in check(tmp_path, inputs, "V8", "NoFault", {"rejectConfirmation": True})


def test_refund_every_duplicate_effect(tmp_path, inputs):
    # Allow INV-03's known failure only in this probe to inspect the suffix of the run.
    checks = inputs[1]
    del checks.invariants["NoDoubleCharge"]
    checks.witnesses["DoubleDebitCancelled"] = [
        "and", ["=", "$business.status", "CANCELLED"], ["=", ["len", "$business.charges"], 2]]
    trace = check(tmp_path, inputs, "V3", "ResponseLoss", {"rejectConfirmation": True},
                  "Unreachable_DoubleDebitCancelled")
    last = trace["state"][-1][1]
    assert [row["chargeEffectId"] for row in last["refunds"]] == [1, 2]
    assert last["balance"] == 10000


def test_replay_real_rejection_after_unknown(tmp_path, inputs):
    inputs[1].witnesses["NegativeReplay"] = [
        "and", inputs[1].witnesses["NoFunds"], "$chargeReceiptReplayed"]
    trace = check(tmp_path, inputs, "V8", "ResponseLoss", {"initialBalance": 500},
                  "Unreachable_NegativeReplay")
    observations = [s["observation"] for _, s in trace["state"]]
    assert observations.index("Unknown(timeout)") < observations.index("Known(Rejected)")


def test_timeout_policy_only_applies_to_forward_operations(tmp_path, inputs):
    trace = check(tmp_path, inputs, "V6", "RefundLoss", {"rejectConfirmation": True},
                  "Unreachable_CompensationRecovery")
    actions = [action["name"] for _, action, _ in trace["action"]]
    assert "Step_ReplayRefund" in actions and "Step_AssumeFailure" not in actions
