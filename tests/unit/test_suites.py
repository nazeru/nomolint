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
        safety = results[name]["safety"]
        assert results[name]["matched"] and safety["exhaustive"] and safety["queued"] == 0
        if case.progress:
            assert not results[name]["deadlock"]
            work, live = results[name]["work"], results[name]["liveness"]
            if case.progress == "lost_work":
                assert safety["status"] == "passed"
                assert work["reports"] == {"WorkAvailable": 1}
                assert live["reports"] == {"Live01": 1}
                assert live["status"] == "liveness_violation" and live["exitCode"] == 13
                assert live["trace"] == name + ".live.json"
                assert work["trace"] == name + ".work.json"
                continue
            assert live["status"] == work["status"] == "passed"
            assert live["distinct"] == work["distinct"] == safety["distinct"]
        search = results[name]["search"]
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


@pytest.mark.parametrize("name,command", [
    ("V8RequestLoss", "Reserve"), ("V8ChargeLoss", "Charge"), ("V2RequestLoss.work", "Reserve"),
])
def test_request_loss_before_delivery(name, command):
    actions, states = trace(name)
    i = actions.index("DropRequest" + command + "First")
    before, waiting, expired = states[i:i + 3]
    assert before["worker"] == "prepared" and before["dispatches"] == 1
    assert before["requestsLeft"] == 1 and waiting["requestsLeft"] == 0
    assert waiting["worker"] == "waiting" and waiting["request"] == states[0]["request"]
    assert waiting["suppressedExchange"] == before["attempt"] == waiting["attempt"]
    assert waiting["attempt"]["attempt"] == 1
    assert actions[i + 1] == "Timeout" and expired["observation"] == "Unknown(timeout)"
    assert expired["suppressedExchange"] == states[0]["suppressedExchange"]
    for key in ("stock", "reservation", "balance", "charges", "reserveReceipt", "chargeReceipt"):
        assert before[key] == waiting[key] == expired[key]
    if name.startswith("V8"):
        assert actions[i + 2] == "Retry" and states[i + 3]["attempt"]["attempt"] == 2
        assert actions.count("Commit" + command) == 1 and states[-1]["status"] == "CONFIRMED"
    else:
        assert before["reserveIntent"] == expired["reserveIntent"] == "CLAIMED"
        assert actions[-1] == "Timeout"


@pytest.mark.parametrize("name,mark", [("V2RequestLoss", "CLAIMED"), ("V4CreationCrash", "ABSENT")])
def test_stuttering_after_loss_of_work(name, mark):
    _, work = trace(name + ".work")
    temporal = load(MODEL / "generated/evidence" / (name + ".live.json"))["counterexample"]
    index, last = temporal["state"][-1]
    assert last == work[-1] and last["reserveIntent"] == mark
    assert temporal["loop"] == {"kind": "stuttering", "startState": index}
    assert last["status"] == "PENDING" and last["phase"] == "reserve"
    assert last["stock"] == 10 and last["balance"] == 10000
    if name.startswith("V4"):
        assert last["runningOrder"] and last["generationOrder"] == 1
        assert last["worker"] == "idle" and last["dispatches"] == 0


@pytest.mark.parametrize("name,cut,owner", [
    ("V8CreationCrash", "AfterCreation", "Order"),
    ("V4CreationCrash.work", "BetweenCommits", "Order"),
    ("V8ResponseCrash", "ChargeResponse", "Order"),
    ("V8HandlerCrash", "PaymentCommit", "Payment"),
    ("V8InFlightCrash", "InFlight", "Order"),
])
def test_crash_frame_and_recovery(name, cut, owner):
    actions, states = trace(name)
    model, _, _ = read_inputs(MODEL / "ir")
    i = actions.index("Crash" + cut)
    j = actions.index("Restart" + owner)
    before, down = states[i:i + 2]
    assert i < j and before["crashesLeft"] == 1 and down["crashesLeft"] == 0
    assert before["running" + owner] and not down["running" + owner]
    assert states[j + 1]["running" + owner] and states[j + 1]["generation" + owner] == 1
    for key, var in model.variables.items():
        if var.owner == owner.lower() and var.storage == "volatile":
            assert down[key] == states[0][key]
        elif key != "suppressedExchange" or cut != "PaymentCommit":
            assert before[key] == down[key]
    if cut == "BetweenCommits":
        assert before["worker"] == "writingIntent" and "PersistIntent" not in actions
        return
    assert states[-1]["status"] == "CONFIRMED" and len(states[-1]["charges"]) == 1
    if cut == "AfterCreation":
        assert down["reserveIntent"] == "READY" and actions[j + 1] == "SelectIntent"
    if cut == "ChargeResponse":
        assert before["raw"]["outcome"] == "Accepted" and before["chargeIntent"] == "READY"
        assert actions[i - 1] == "DeliverResponse" and actions[j + 1] == "Retry"
        assert before["balance"] == 9000 and before["attempt"]["generation"] == 0
        assert states[j + 2]["attempt"]["generation"] == 1
    if cut == "PaymentCommit":
        assert down["suppressedExchange"] == before["attempt"] and "Timeout" in actions
    if cut in ("ChargeResponse", "PaymentCommit"):
        assert actions.count("CommitCharge") == 1 and actions.count("ReplayCharge") == 1
    if cut == "InFlight":
        k = actions.index("DiscardOldResponse")
        assert states[k]["response"]["exchange"]["generation"] < states[k]["generationOrder"]
        assert states[k + 1]["response"] == states[0]["response"]
        for k, step in enumerate(actions):
            if step == "DeliverResponse":
                assert states[k]["response"]["exchange"]["generation"] == states[k]["generationOrder"]


def test_independent_budgets_in_one_execution():
    actions, states = trace("V8Combined")
    counters = ("requestsLeft", "lossesLeft", "crashesLeft")
    assert [states[0][k] for k in counters] == [2, 1, 1]
    for i, action in enumerate(actions):
        for key, prefix in zip(counters, ("DropRequest", "DropAfter", "Crash"), strict=True):
            assert states[i][key] - states[i + 1][key] == int(action.startswith(prefix))
    assert not any(states[-1][k] for k in counters)
    assert states[-1]["status"] == "CONFIRMED" and states[-1]["chargeReceiptReplayed"]
