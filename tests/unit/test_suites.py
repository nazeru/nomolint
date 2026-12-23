"""Inspect actual TLC traces as well as the safety and search summaries."""
import json
from pathlib import Path

import pytest

from nomolint.__main__ import generate, read_inputs

MODEL = Path(__file__).resolve().parents[2] / "model"
LICENSE = MODEL / "license"


def load(path):
    return json.loads(path.read_bytes())


def trace(name, folder=MODEL):
    data = load(folder / "generated/evidence" / f"{name}.json")["counterexample"]
    return [edge[1]["name"].removeprefix("Step_") for edge in data["action"]], [
        s for _, s in data["state"]
    ]


@pytest.mark.parametrize("folder", [MODEL, LICENSE])
def test_suite_evidence(folder, tmp_path):
    cases = generate(folder / "ir", tmp_path)
    out = folder / "generated"
    for path in tmp_path.iterdir():
        assert path.read_bytes().splitlines() == (out / path.name).read_bytes().splitlines()
    results = load(out / "evidence/cases.json")
    assert cases.keys() == results.keys()
    for name, case in cases.items():
        safety, search = results[name]["safety"], results[name]["search"]
        assert results[name]["matched"] and safety["exhaustive"] and safety["queued"] == 0
        assert safety["distinct"] > 0 and search["exitCode"] == 12
        assert search["trace"] == name + ".json"
        module = "Generated" + case.plan
        for run in (safety, search):
            assert run["args"][-1] == module + ".tla" and name + ".cfg" in run["args"]
        if case.violation:
            assert safety["status"] == search["status"] == "violated"
            assert set(safety["reports"]) == set(search["reports"]) == {"Check_" + case.violation}
        else:
            assert safety["status"] == "passed" and not safety["reports"]
            assert search["status"] == "witness" and search["reports"] == {"Unreachable_" + case.witness: 1}
        actions, states = trace(name, folder)
        mapping = load(out / (module + ".map.json"))
        assert len(states) == len(actions) + 1
        for action in actions:
            binding = mapping["Step_" + action]
            assert binding["ir_action"] == action
            if folder == LICENSE:
                assert all(s["origin"] == "synthetic" for s in binding["sources"])


@pytest.mark.parametrize("name,stock,balance,reason,ops", [
    ("V8NoStock", 1, 10000, "insufficient_stock", ["reserve"]),
    ("V8NoFunds", 10, 500, "insufficient_funds", ["reserve", "charge", "release"]),
    ("V8Compensate", 10, 10000, "confirmation_rejected", ["reserve", "charge", "refund", "release"]),
])
def test_cancellation(name, stock, balance, reason, ops):
    actions, states = trace(name)
    first, last = states[0], states[-1]
    assert first["stock"] == last["stock"] == stock
    assert first["balance"] == last["balance"] == balance
    assert (last["status"], last["phase"], last["reason"]) == ("CANCELLED", "done", reason)
    assert actions[-1] == "CancelOrder"
    for op in ("reserve", "charge", "refund", "release"):
        assert last[op + "Intent"] == ("DONE" if op in ops else "ABSENT")
        assert (last[op + "Receipt"] != "None") == (op in ops)
    if "refund" in ops:
        assert actions.index("RejectConfirmation") < actions.index("CommitRefund") < actions.index("CommitRelease")
        debit, = last["charges"]
        credit, = last["refunds"]
        assert credit["chargeEffectId"] == debit["effectId"]
        assert credit["amount"] == debit["amount"] == 1000
        assert credit["account"] == debit["account"] == "alice"
        for op in ("refund", "release"):
            committed = states[actions.index("Commit" + op.title()) + 1]
            assert committed["phase"] == op and committed[op + "Intent"] == "READY"
            assert committed[op + "Receipt"] == "Accepted"
    else:
        assert not last["charges"] and not last["refunds"]
        assert last[("charge" if "charge" in ops else "reserve") + "Receipt"] == "Rejected"
        assert any(s["observation"] == "Known(Rejected)" for s in states)


@pytest.mark.parametrize("op", ["Charge", "Refund", "Release"])
def test_loss_retry_preserves_effects(op):
    name = "V8ResponseLoss" if op == "Charge" else "V8" + op + "Loss"
    actions, states = trace(name)
    commit = actions.index("Commit" + op)
    assert actions[commit + 1:commit + 4] == ["DropAfterCommit" + op, "Timeout", "Retry"]
    assert actions.count("Commit" + op) == 1
    replay = actions.index("Replay" + op)
    before, after = states[commit + 1], states[replay + 1]
    assert before["attempt"]["operationId"] == after["attempt"]["operationId"]
    assert before["attempt"]["attempt"] == 1 and after["attempt"]["attempt"] == 2
    for key in ("stock", "balance", "charges", "refunds", "reservation", "releaseOperationId"):
        assert before[key] == after[key]
    assert states[-1]["status"] == ("CONFIRMED" if op == "Charge" else "CANCELLED")


@pytest.mark.parametrize("name", ["V6ResponseLoss", "V7Compensate"])
def test_inv05_counterexamples(name):
    actions, states = trace(name)
    last = states[-1]
    assert actions[-1] == "CancelOrder" and last["status"] == "CANCELLED"
    assert last["stock"] == 10 and last["balance"] == 9000
    assert len(last["charges"]) == 1 and last["chargeReceipt"] == "Accepted"
    assert last["releaseOperationId"] == "saga-1:release"
    assert last["refundIntent"] == "ABSENT" and not last["refunds"]
    if name == "V6ResponseLoss":
        drop = actions.index("DropAfterCommitCharge")
        assert actions[drop + 1:drop + 4] == ["Timeout", "AssumeFailure", "RejectCharge"]
        assumed = states[drop + 3]
        assert assumed["observation"] == "Unknown(timeout)" and assumed["worker"] == "syntheticRejected"
        assert last["reason"] == "assumed_timeout" and "Retry" not in actions
    else:
        assert states[actions.index("RejectConfirmation") + 1]["phase"] == "release"
        assert "Timeout" not in actions and last["reason"] == "confirmation_rejected"


def test_synthetic_allocation():
    _, _, suite = read_inputs(LICENSE / "ir")
    assert suite.plans["AckLoss"].boundaries == ["AllocateSeat"]
    for variant in ("Replay", "Repeat"):
        actions, states = trace(variant + "AckLoss", LICENSE)
        assert actions[3:6] == ["DropAfterAllocateSeat", "Timeout", "Retry"]
        last = states[-1]
        if variant == "Replay":
            assert "ReplayDecision" in actions and last["accessState"] == "GRANTED"
            assert len(last["assignments"]) == 1
        else:
            assert actions[-1] == "AllocateSeat" and last["accessState"] == "REQUESTED"
            first, second = last["assignments"]
            assert first["seat"] == second["seat"] and first["serial"] != second["serial"]
