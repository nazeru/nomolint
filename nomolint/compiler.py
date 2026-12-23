"""Compile typed, simultaneous assignments into a TLA+ action system."""
import re
from dataclasses import dataclass

from .faults import expand, validate_candidate
from .ir import Action, Checks, Expressions, FaultPlan, Model, Scalar, Types, require, unique


@dataclass
class Program:
    tla: str
    mapping: dict
    invariants: list[str]
    policies: list[str]
    inputs: dict[str, Scalar]

    def config(self, settings: dict[str, bool], inputs: dict[str, Scalar] | None = None) -> str:
        require(set(settings) == set(self.policies), "policy bindings do not match")
        inputs = inputs or {}
        require(inputs.keys() <= self.inputs.keys(), "unknown input binding")
        lines = ["SPECIFICATION Spec"]
        if settings or self.inputs:
            lines.append("CONSTANTS")
            for key, default in self.inputs.items():
                value = inputs.get(key, default)
                require(type(value) is type(default) and 0 <= value <= 2147483647,
                        f"invalid input {key}")
                lines.append(f"    {key} = {str(value).upper()}")
            for key in self.policies:
                require(type(settings[key]) is bool, f"expected Bool for {key}")
                lines.append(f"    {key} = {str(settings[key]).upper()}")
        lines += ["INVARIANTS", *("    " + i for i in self.invariants)]
        return "\n".join(lines) + "\n"


def conjunction(name, terms):
    return f"{name} ==\n" + "\n".join("    /\\ " + term for term in terms)


def compile_model(model: Model, checks: Checks, plan: FaultPlan, module: str) -> Program:
    require(re.fullmatch("[A-Z][A-Za-z0-9]*", module), "invalid module name")
    unique(model.participants)
    unique(["vars", "business", "lossesLeft", "faultBudget",
            *model.inputs, *model.constants, *model.policies, *model.variables])
    unique(["Init", "Spec", "Next", "TypeOK", *checks.invariants, *checks.witnesses])
    types = Types(model)
    lines = [f"---- MODULE {module} ----", "EXTENDS Integers, Sequences, FiniteSets",
             "RECURSIVE Sum_(_)\nSum_(xs_) == IF xs_ = <<>> THEN 0 ELSE Head(xs_) + Sum_(Tail(xs_))"]
    bindings = [*model.inputs, *model.policies]
    if bindings:
        lines.append("CONSTANTS " + ", ".join(bindings))
    constants = {k: "Bool" if type(v) is bool else "Int" for k, v in model.inputs.items()}
    for name, obj in model.constants.items():
        types.domain(obj.type)
        value = Expressions(types, constants).emit(obj.value, obj.type)
        constants[name] = obj.type
        lines.append(f"{name} == {value}")
    lines.append(f"faultBudget == {plan.budget}")
    params = {**constants, **dict.fromkeys(model.policies, "Bool")}
    variables = model.variables
    state = {name: var.type for name, var in variables.items()}
    state["lossesLeft"] = "Int"
    names = ", ".join(state)
    lines += ["VARIABLES " + names, f"vars == <<{names}>>"]
    initial, domains = [], []
    for key, var in variables.items():
        require(var.owner in model.participants, f"unknown owner of {key}")
        domains.append(f"{key} \\in {types.domain(var.type)}")
        initial.append(f"{key} = {Expressions(types, params).emit(var.value, var.type)}")
    lines += [conjunction("Init", initial + ["lossesLeft = faultBudget"]),
              conjunction("TypeOK", domains + ["lossesLeft \\in 0..faultBudget"])]

    def compile_action(name: str, action: Action, fault=False):
        owner = action.owner
        boundary = action.boundary
        require(owner in model.participants, f"{name}: unknown owner")
        require(bool(action.sources) or boundary == "environment", f"{name}: missing source")
        atomic = boundary in ("commit", "command_commit", "result_commit", "replay")
        require(atomic == bool(action.group), f"{name}: invalid atomic group")
        communication = boundary in ("send", "receive", "reply", "timeout") or fault
        scope = {**params}
        for key, var in variables.items():
            if var.storage == "channel":
                if fault or (communication and key in action.updates):
                    scope[key] = var.type
            elif var.owner == owner and var.storage != "monitor":
                scope[key] = var.type
        if fault:
            scope["lossesLeft"] = "Int"
        elif boundary == "environment":
            scope.update(state)
        expr = Expressions(types, scope)
        terms = [expr.emit(g, "Bool") for g in action.guards]
        if action.candidate:
            expr.emit(action.candidate.condition, "Bool")
        writes = set()
        channels = 0
        durable = 0
        for key, value in action.updates.items():
            if key == "lossesLeft" and fault:
                typ = "Int"
            else:
                var = variables.get(key)
                require(var is not None, f"{name}: unknown target {key}")
                if var.storage == "channel":
                    require(communication, f"{name}: invalid channel write")
                    channels += 1
                else:
                    require(var.owner == owner, f"{name}: foreign write to {key}")
                    if var.storage == "durable":
                        require(atomic and boundary != "replay", f"{name}: write outside commit")
                        durable += 1
                typ = var.type
            writes.add(key)
            terms.append(f"{key}' = {expr.emit(value, typ)}")
        require(channels == int(communication), f"{name}: expected one slot per exchange")
        require(not atomic or boundary == "replay" or durable, f"{name}: empty commit")
        require(fault or boundary != "environment" or not writes, f"{name}: expected stutter")
        unchanged = [key for key in state if key not in writes]
        if unchanged:
            terms.append("UNCHANGED <<" + ", ".join(unchanged) + ">>")
        tla_name = "Step_" + name
        lines.append(conjunction(tla_name, terms))
        mapping[tla_name] = {
            "ir_action": name, "owner": owner, "boundary": boundary,
            "atomic_group": action.group, "abstract": boundary == "environment",
            "sources": [s.model_dump() for s in action.sources],
        }

    mapping = {}
    for name, action in model.actions.items():
        validate_candidate(model, name, action)
        compile_action(name, action)
    extra = expand(model, plan)
    unique([*model.actions, *extra])
    for target, (name, action) in zip(plan.boundaries, extra.items(), strict=True):
        compile_action(name, action, fault=True)
        mapping["Step_" + name].update(rule=plan.rule, after=target, boundary="post_commit_pre_reply")
    lines += ["Next ==\n" + "\n".join("    \\/ " + name for name in mapping),
              "Spec == Init /\\ [][Next]_vars"]

    # Policy, volatile state, channels and monitors are invisible to business checks.
    durable = {k: v.type for k, v in variables.items() if v.storage == "durable"}
    project = Expressions(types, {**constants, **durable})
    fields = {}
    entries = []
    for key, obj in model.projection.items():
        types.domain(obj.type)
        fields[key] = obj.type
        entries.append(f"{key} |-> {project.emit(obj.value, obj.type)}")
    lines.append("business == [" + ",\n             ".join(entries) + "]")
    # Expose the computed record as a separate nominal type in the check scopes.
    types.records["_View"] = fields
    business = {**constants, "business": "_View"}
    safety = Expressions(types, business)
    probes = Expressions(types, {**business, **state, "faultBudget": "Int"})
    invariants = ["TypeOK"]
    for name, pred in checks.invariants.items():
        label = "Check_" + name
        lines.append(f"{label} == {safety.emit(pred, 'Bool')}")
        invariants.append(label)
    for name, pred in checks.witnesses.items():
        lines.append(f"Unreachable_{name} == ~({probes.emit(pred, 'Bool')})")
    lines.append("====")
    return Program("\n\n".join(lines) + "\n", mapping, invariants, model.policies, model.inputs)
