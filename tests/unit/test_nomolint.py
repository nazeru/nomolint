import ast
import json
import re
from pathlib import Path

import pytest

from nomolint.__main__ import generate, read_inputs
from nomolint.compare import compare_trace
from nomolint.compiler import compile_model
from nomolint.faults import expand
from nomolint.ir import Checks, FaultPlan, Model, Suite
from nomolint.tlc import classify

ROOT = Path(__file__).resolve().parents[2]
IR = ROOT / "model/ir"
OUT = ROOT / "model/generated"


@pytest.fixture
def inputs():
    return read_inputs(IR)


def compile_case(inputs, plan="ResponseLoss"):
    model, checks, suite = inputs
    return compile_model(model, checks, suite.plans[plan], "Example")


@pytest.mark.parametrize(("path", "wrong"), [
    ("version", True),
    ("variables.balance.type", "Money"),
    ("variables.balance.value", True),
    ("variables.worker.value", "bogus"),
    ("variables.balance.owner", "ghost"),
    ("constants.amount.value", "$balance"),
    ("actions.LearnResponse.guards", [["=", "$raw.missing", "$attempt"]]),
    ("actions.LearnResponse.guards", [["=", "$raw.exchange", "$raw.outcome"]]),
    ("actions.LearnResponse.guards", [["=", "$worker", "$phase"]]),
    ("actions.CommitCharge.guards", ["$balance"]),
    ("actions.CommitCharge.guards", ["$stock"]),
    ("actions.CommitCharge.guards", [["=", "$balance", "1000"]]),
    ("actions.CommitCharge.guards", [["eval", "TRUE"]]),
    ("actions.CommitCharge.guards", [["+", 1]]),
    ("actions.CommitCharge.updates.charges", ["append", "$charges", {"amount": 1}]),
    ("actions.CommitRefund.updates.refunds", ["concat", "$refunds", "$charges"]),
    ("actions.CommitRefund.updates.refunds", ["map", "$charges", "row", "row", "$row"]),
    ("actions.CommitRefund.updates.refunds", ["map", "$charges", "row", "pos", "$row"]),
    ("actions.CommitRefund.updates.refunds", ["filter", "$refunds", "x)", True]),
    ("actions.CommitRefund.updates.refunds", ["filter", "$refunds", "balance", True]),
    ("actions.CommitRefund.updates.refunds", ["filter", "$refunds", "row", "$row.amount"]),
    ("actions.CommitRefund.updates.refunds", ["filter", "$refunds", "row", "$row.missing"]),
    ("actions.CommitRefund.updates.refunds", ["filter", "$refunds", "row", "$stock"]),
    ("actions.CommitRefund.updates.refunds", ["filter", "$balance", "row", True]),
    ("actions.CommitCharge.updates.balance", ["if", True, 1, False]),
    ("actions.CommitCharge.updates.balance", "balance - amount"),
    ("actions.CommitCharge.updates.unknown", 1),
    ("actions.CommitCharge.updates.stock", 1),
    ("actions.CommitCharge.group", None),
    ("actions.CommitCharge.candidate.reply", "CommitReserve"),
    ("actions.CommitCharge.candidate.reply", "MissingReply"),
    ("actions.SendRequest.updates.unknown", 1),
    ("actions.CommitCharge.candidate.condition", "$balance"),
    ("actions.CommitCharge.candidate.suppressed", "request"),
    ("actions.ReplayCharge.updates.paymentPc", "committed"),
    ("actions.SendRequest.updates.status", "CONFIRMED"),
    ("actions.SendChargeResponse.updates.paymentPc", "received"),
    ("projection.balance.value", "$idempotentCharge"),
    ("projection.status.value", "$worker"),
])
def test_invalid_ir(inputs, path, wrong):
    model, checks, suite = inputs
    data = model.model_dump()
    node = data
    *parents, key = path.split(".")
    for part in parents:
        node = node[part]
    node[key] = wrong
    with pytest.raises(ValueError):
        compile_case((Model.model_validate(data), checks, suite))


@pytest.mark.parametrize("reference", ["$idempotentCharge", "$chargeReceiptReplayed", "$status"])
def test_business_properties_are_scoped(inputs, reference):
    inputs[1].invariants["Leak"] = ["=", reference, reference]
    with pytest.raises(ValueError, match="inaccessible"):
        compile_case(inputs)


@pytest.mark.parametrize("target", ["SettleResult", "ReplayCharge", "SendChargeResponse",
                                    "Unknown", "SendRequest", "Timeout"])
def test_inapplicable_fault(inputs, target):
    inputs[2].plans["ResponseLoss"].boundaries = [target]
    with pytest.raises(ValueError, match="inapplicable"):
        compile_case(inputs)


def test_f2_is_local_reusable_and_non_destructive(inputs):
    model, _, suite = inputs
    original = model.model_dump()
    plain = compile_case(inputs, "NoFault")
    assert "DropAfter" not in plain.tla
    for step in ("Reserve", "Charge", "Refund", "Release"):
        plan = FaultPlan(rule="F2", budget=1, boundaries=["Commit" + step])
        suite.plans["ResponseLoss"] = plan
        program = compile_case(inputs)
        name, = expand(model, plan)
        drop = expand(model, plan)[name]
        assert drop.updates["suppressedExchange"] == "$" + step.lower() + "Exchange"
        assert drop.updates["lossesLeft"] == ["-", "$lossesLeft", 1]
        assert "response" not in drop.updates
        assert all(model.variables[k].storage == "volatile"
                   for k in drop.updates.keys() - {"suppressedExchange", "lossesLeft"})
        commit = model.actions["Commit" + step]
        pc = commit.candidate.pc
        assert ["=", "$" + pc, commit.updates[pc]] in drop.guards
        assert program.mapping["Step_" + name]["abstract"]
        assert program.mapping["Step_" + name]["after"] == "Commit" + step
        assert "Step_Send" + step + "Response" in program.mapping
    assert model.model_dump() == original
    assert plain == compile_case(inputs, "NoFault")


def test_schema_and_generated_files_are_current(tmp_path):
    generate(IR, tmp_path)
    for path in tmp_path.iterdir():
        assert path.read_text() == (OUT / path.name).read_text()
    for cls in (Model, Checks, Suite):
        assert json.loads((IR / f"{cls.__name__.lower()}.schema.json").read_bytes()) == cls.export_schema()


def test_reject_duplicates(tmp_path):
    (tmp_path / "order.json").write_text('{"version":1,"version":1}')
    with pytest.raises(ValueError, match="duplicate"):
        read_inputs(tmp_path)


def test_policy_bindings(inputs):
    program = compile_case(inputs)
    with pytest.raises(ValueError):
        program.config({"idempotentCharge": 1})
    with pytest.raises(ValueError):
        program.config({})
    variants = inputs[2].variants
    for variant, policy in (("V3", "idempotentCharge"), ("V6", "assumeTimeoutFailed"),
                            ("V7", "refundOnRejection")):
        diff = {k for k, v in variants[variant].items() if variants["V8"][k] != v}
        assert diff == {policy}
    for wrong in ({"initialBalance": True}, {"rejectConfirmation": 1}, {"initialStock": -1},
                  {"initialStock": 2**31}, {"idempotentCharge": False}):
        with pytest.raises(ValueError):
            program.config(variants["V8"], wrong)


@pytest.mark.parametrize("plan", ["ResponseLoss", "Combined", "CreationCrash", "ResponseCrash", "HandlerCrash"])
def test_generated_frame_and_sources(inputs, plan):
    program = compile_case(inputs, plan)
    variables = set(re.search(r"VARIABLES (.*)", program.tla)[1].split(", "))
    assert set(inputs[0].variables) | {"lossesLeft"} <= variables
    for label, binding in program.mapping.items():
        body = program.tla.split(label + " ==\n")[1].split("\n\n")[0]
        written = set(re.findall(r"(\w+)' =", body))
        unchanged = set(re.search(r"UNCHANGED <<(.*)>>", body)[1].split(", "))
        assert written.isdisjoint(unchanged)
        assert written | unchanged == variables
        assert binding["abstract"] or binding["sources"]
        for source in binding["sources"]:
            if source.get("origin") == "synthetic":
                assert binding["boundary"] == "discard"
                continue
            node = ast.parse((ROOT / source["file"]).read_bytes())
            for name in source["function"].split("."):
                node, = [child for child in node.body if getattr(child, "name", "") == name]


def test_tlc_continue_and_errors():
    summary = ("Model checking completed. No error has been found.\n"
               "35 states generated, 33 distinct states found, 0 states left on queue.\n"
               "Finished in 01s\n")
    report = "Error: Invariant Check_X is violated.\n"
    result = classify(report * 2 + summary, 0)
    assert result["status"] == "violated" and result["reports"] == {"Check_X": 2}
    assert classify(report + summary, 12, "Check_X")["status"] == "witness"
    assert classify(report + summary, 12, "Other")["status"] == "violated"
    assert classify(summary, 0, "Other")["status"] == "unreachable"
    assert classify("Error: Deadlock reached.\n" + summary, 0)["status"] == "deadlock"
    for output in ("", "Error: parsing\n" + summary):
        with pytest.raises(RuntimeError):
            classify(output, 0)


def test_tlc_evidence():
    results = json.loads((OUT / "evidence/results.json").read_bytes())
    for variant in ("V3", "V8"):
        for plan, states in (("NoFault", 21), ("ResponseLoss", 33)):
            case = variant + plan
            assert results["graphs"][case]["sameLabelledGraph"]
            assert results["graphs"][case]["sameSafety"]
            for kind in ("manual", "generated"):
                run = results["runs"][case + "_" + kind]
                assert run["exhaustive"] and run["distinct"] == states
                if case == "V3ResponseLoss":
                    assert run["status"] == "violated"
                    assert [k.removeprefix("Check_") for k in run["reports"]] == ["NoDoubleCharge"]
                else:
                    assert run["status"] == "passed"
    mapping = json.loads((OUT / "GeneratedResponseLoss.map.json").read_bytes())
    for name in ("V3Counterexample", "V8Recovery"):
        filename = name + ".json"
        comparison = compare_trace(filename)
        assert comparison["sameData"] and comparison["sameLabels"]
        trace = json.loads((OUT / "evidence" / filename).read_bytes())["counterexample"]
        actions = [mapping[edge[1]["name"]]["ir_action"] for edge in trace["action"]]
        assert actions.index("DropAfterCommitCharge") < actions.index("Timeout") < actions.index("Retry")
        last = trace["state"][-1][1]
        if name == "V3Counterexample":
            assert actions[-1] == "CommitCharge"
            assert len(last["charges"]) == 2 and last["balance"] == 8000
            assert len({c["operationId"] for c in last["charges"]}) == 1
        else:
            assert last["chargeReceiptReplayed"] and last["lossesLeft"] == 0
            assert last["status"] == "CONFIRMED" and len(last["charges"]) == 1


@pytest.mark.parametrize("rule,boundary", [
    ("F1", "AfterCreation"), ("F1", "CommitCharge"), ("F1", "Unknown"),
    ("F3", "ReserveFirst"), ("F3", "SendRequest"), ("F2", "BetweenCommits"),
])
def test_site_kind_required(inputs, rule, boundary):
    model, checks, _ = inputs
    with pytest.raises(ValueError, match="inapplicable"):
        compile_model(model, checks, FaultPlan(rule=rule, budget=1, boundaries=[boundary]), "Probe")


@pytest.mark.parametrize("field,value", [
    ("timeout", "Retry"), ("suppressed", "request"), ("exchange", "raw"), ("pc", "stock"),
    ("condition", "$stock"), ("action", "DeliverResponse"),
])
def test_invalid_loss_site(inputs, field, value):
    setattr(inputs[0].sites["ReserveFirst"], field, value)
    with pytest.raises(ValueError):
        compile_case(inputs, "RequestLoss")


def test_check_cut_owner_and_budget(inputs):
    model, checks, suite = inputs
    bad = suite.plans["Combined"].model_copy(deep=True)
    bad.rules.append(bad.rules[0])
    with pytest.raises(ValueError, match="duplicate"):
        compile_model(model, checks, bad, "Probe")
    with pytest.raises(ValueError, match="inconsistent"):
        compile_model(model, checks, FaultPlan(rule="F1", budget=0, boundaries=["ReserveFirst"]), "Probe")
    model.sites["ChargeResponse"].action = "ReceiveCharge"
    with pytest.raises(ValueError, match="invalid crash boundary"):
        compile_case(inputs, "ResponseCrash")


def test_progress_predicates_and_fairness(inputs):
    program = compile_case(inputs, "Combined")
    assert "WorkAvailable == " in program.tla and "Live01 == Created ~> Terminal" in program.tla
    assert "WF_vars(Step_RestartOrder)" in program.tla
    assert "WF_vars(Step_Retry)" in program.tla
    assert all("WF_vars(Step_" + prefix not in program.tla
               for prefix in ("Drop", "Crash", "TerminalIdle", "EmptyPoll"))
    assert "runningOrder" in program.tla.split("Step_Retry ==\n")[1].split("\n\n")[0]
    inputs[1].progress.terminal = ["=", "$reserveIntent", "DONE"]
    with pytest.raises(ValueError, match="inaccessible"):
        compile_case(inputs, "Combined")
