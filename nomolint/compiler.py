"""Compile typed, simultaneous assignments into a TLA+ action system."""
import re
from dataclasses import dataclass
from hashlib import sha256

from .faults import RULES, Injected, budgets, expand, process_label
from .ir import (Action, Checks, CombinedPlan, Expressions, FaultPlan, Model,
                 Scalar, Types, require, unique)


@dataclass
class Program:
    tla: str
    mapping: dict
    metadata: dict
    invariants: list[str]
    policies: list[str]
    inputs: dict[str, Scalar]
    progress: bool

    def config(self, settings: dict[str, bool], inputs: dict[str, Scalar] | None = None,
               mode="safety") -> str:
        require(mode == "safety" or (self.progress and mode in ("work", "live")),
                "missing progress predicates or invalid mode")
        require(set(settings) == set(self.policies), "policy bindings do not match")
        inputs = inputs or {}
        require(inputs.keys() <= self.inputs.keys(), "unknown input binding")
        lines = ["SPECIFICATION FairSpec" if mode == "live" else "SPECIFICATION Spec"]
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
        if mode == "safety":
            lines += ["INVARIANTS", *("    " + i for i in self.invariants)]
        elif mode == "work":
            lines.append("INVARIANT WorkAvailable")
        else:
            lines.append("PROPERTY Live01")
        return "\n".join(lines) + "\n"


def conjunction(name, terms):
    return f"{name} ==\n" + "\n".join("    /\\ " + term for term in terms)


def compile_model(model: Model, checks: Checks, plan: FaultPlan | CombinedPlan, module: str) -> Program:
    require(re.fullmatch("[A-Z][A-Za-z0-9]*", module), "invalid module name")
    unique(model.participants)
    unique(model.observations)
    require(set(model.observations) <= model.variables.keys(), "unknown observation variable")
    require(model.restarts.keys() <= set(model.participants), "unknown restart owner")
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
    specs = budgets(plan)
    extra = expand(model, plan)
    unique([*model.actions, *extra])
    processes = {step.owner for step in extra.values() if step.kind == "restart"}
    targets = {step.target: step.owner for step in extra.values()
               if step.rule == "F3" and step.target}
    # Inactive counters are constants so shared witness definitions still typecheck.
    system = {}
    limits = {}
    for rule, (counter, limit, _) in RULES.items():
        n = specs[rule].budget if rule in specs else 0
        lines.append(f"{limit} == {n}")
        limits[limit] = "Int"
        if n or rule == "F2":
            system[counter] = ("Int", limit, "0.." + limit)
        else:
            lines.append(f"{counter} == 0")
            limits[counter] = "Int"
    for owner in sorted(processes):
        system["running" + process_label(owner)] = ("Bool", "TRUE", "BOOLEAN")
        system["generation" + process_label(owner)] = ("Int", "0", "0..crashBudget")
    for target in targets:
        system["armed" + target] = ("Bool", "FALSE", "BOOLEAN")
    unique(["vars", "business", "generation", *system, *limits,
            *model.inputs, *model.constants, *model.policies, *model.variables])
    params = {**constants, **dict.fromkeys(model.policies, "Bool")}
    variables = model.variables
    variable_metadata = {k: {"owner": var.owner, "storage": var.storage}
                         for k, var in variables.items()}
    variable_metadata.update({k: {"storage": "system"} for k in system})
    for owner in processes:
        label = process_label(owner)
        for key in ("running" + label, "generation" + label):
            variable_metadata[key]["owner"] = owner
    for target, owner in targets.items():
        variable_metadata["armed" + target]["owner"] = owner
    state = {name: var.type for name, var in variables.items()}
    state.update({key: typ for key, (typ, _, _) in system.items()})
    names = ", ".join(state)
    lines += ["VARIABLES " + names, f"vars == <<{names}>>"]
    initial, domains = [], []
    for key, var in variables.items():
        require(var.owner in model.participants, f"unknown owner of {key}")
        domains.append(f"{key} \\in {types.domain(var.type)}")
        initial.append(f"{key} = {Expressions(types, params).emit(var.value, var.type)}")
    for key, (_, value, domain) in system.items():
        initial.append(f"{key} = {value}")
        domains.append(f"{key} \\in {domain}")
    lines += [conjunction("Init", initial), conjunction("TypeOK", domains)]

    def compile_action(name: str, action: Action):
        fault = isinstance(action, Injected)
        owner = action.owner
        boundary = action.boundary
        require(owner in model.participants, f"{name}: unknown owner")
        require(bool(action.sources) or boundary == "environment", f"{name}: missing source")
        atomic = boundary in ("commit", "command_commit", "result_commit", "replay")
        require(atomic == bool(action.group), f"{name}: invalid atomic group")
        communication = boundary in ("send", "receive", "receive_response", "reply", "timeout", "discard")
        scope = {**params, "generation": "Int"}
        for key, var in variables.items():
            if var.storage == "channel":
                if fault or (communication and key in action.updates):
                    scope[key] = var.type
            elif var.owner == owner and var.storage != "monitor":
                scope[key] = var.type
        if fault:
            scope.update({k: state[k] for k in system})
        elif boundary == "environment":
            scope.update(state)
        expr = Expressions(types, scope)
        expr.locals["generation"] = "generation" + process_label(owner) if owner in processes else "0"
        for site in model.sites.values():
            if site.action == name:
                expr.emit(site.condition, "Bool")
        terms = [expr.emit(g, "Bool") for g in action.guards]
        if owner in processes and not (fault and action.kind == "restart"):
            terms.insert(0, "running" + process_label(owner))
        if action.candidate:
            expr.emit(action.candidate.condition, "Bool")
        writes = set()
        channels = 0
        durable = 0
        for key, value in action.updates.items():
            if key in system and fault:
                typ = state[key]
            else:
                var = variables.get(key)
                require(var is not None, f"{name}: unknown target {key}")
                if var.storage == "channel":
                    require(communication or fault, f"{name}: invalid channel write")
                    if boundary == "discard":
                        require(value == var.value, f"{name}: expected channel reset")
                    channels += 1
                else:
                    require(var.owner == owner, f"{name}: foreign write to {key}")
                    if var.storage == "durable":
                        require(atomic and boundary != "replay", f"{name}: write outside commit")
                        durable += 1
                typ = var.type
            writes.add(key)
            terms.append(f"{key}' = {expr.emit(value, typ)}")
        require(channels <= 1 if fault else channels == int(communication),
                f"{name}: expected one slot per exchange")
        require(boundary != "discard" or len(writes) == 1, f"{name}: discard changes local state")
        require(not atomic or boundary == "replay" or durable, f"{name}: empty commit")
        require(fault or boundary != "environment" or not writes, f"{name}: expected stutter")
        # A cut lasts until this participant takes its next step. Other owners
        # may interleave. A lost send never arms a successful post-send cut.
        for target, participant in targets.items():
            if owner == participant and (fault or boundary != "environment"):
                writes.add("armed" + target)
                terms.append(f"armed{target}' = {str(name == target).upper()}")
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
        if fault:
            binding = mapping[tla_name]
            binding.update(rule=action.rule, boundary=action.kind)
            if action.site:
                binding["site"] = action.site
            if action.target:
                binding["instead_of" if action.rule == "F1" else "after"] = action.target

    mapping = {}
    for name, action in (model.actions | extra).items():
        compile_action(name, action)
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
    probes = Expressions(types, {**business, **state, **limits})
    invariants = ["TypeOK"]
    for name, pred in checks.invariants.items():
        label = "Check_" + name
        lines.append(f"{label} == {safety.emit(pred, 'Bool')}")
        invariants.append(label)
    for name, pred in checks.witnesses.items():
        lines.append(f"Unreachable_{name} == ~({probes.emit(pred, 'Bool')})")
    if p := checks.progress:
        work = ["Step_" + name for name, a in model.actions.items() if a.boundary != "environment"]
        work += ["Step_" + name for name, a in extra.items() if a.kind == "restart"]
        require(work, "progress requires executable steps")
        lines += [f"Created == {safety.emit(p.created, 'Bool')}",
                  f"Terminal == {safety.emit(p.terminal, 'Bool')}",
                  "Work ==\n" + "\n".join("    \\/ " + name for name in work),
                  "WorkAvailable == (Created /\\ ~Terminal) => ENABLED <<Work>>_vars",
                  conjunction("FairSpec", ["Spec", *(f"WF_vars({step})" for step in work)]),
                  "Live01 == Created ~> Terminal"]
    lines.append("====")
    tla = "\n\n".join(lines) + "\n"
    metadata = {
        "module": module, "moduleSha256": sha256(tla.encode()).hexdigest(),
        "faultRules": [{**p.model_dump(), "counter": RULES[p.rule][0], "limit": RULES[p.rule][1]}
                       for p in specs.values() if p.budget],
        "variables": variable_metadata, "observations": model.observations,
    }
    if model.provenance:
        metadata["provenance"] = model.provenance.model_dump(exclude_none=True)
    return Program(tla, mapping, metadata, invariants, model.policies, model.inputs,
                   checks.progress is not None)
