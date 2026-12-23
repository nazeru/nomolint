"""Fault rules on typed communication and process boundaries."""
from .ir import Action, CombinedPlan, CrashSite, FaultPlan, Model, RequestSite, require, unique


def validate_candidate(model: Model, name: str, action: Action):
    c = action.candidate
    require((c is not None) == (action.boundary == "command_commit"),
            f"{name}: only command_commit has a candidate")
    if c is None:
        return
    reply = model.actions.get(c.reply)
    require(reply and reply.boundary == "reply" and reply.owner == action.owner,
            f"{name}: invalid reply reference")
    for field in (c.pc, c.exchange):
        var = model.variables.get(field)
        require(var and var.owner == action.owner and var.storage == "volatile",
                f"{name}: invalid local candidate {field}")
    pc = model.variables[c.pc]
    tag = action.updates.get(c.pc)
    require(tag in model.enums.get(pc.type, []) and pc.value in model.enums[pc.type] and tag != pc.value,
            f"{name}: commit must publish a fresh pc tag")
    for other in model.actions.values():
        if other is not action and c.pc in other.updates:
            value = other.updates[c.pc]
            require(value in model.enums[pc.type] and value != tag,
                    f"{name}: commit tag must have a single producer")
    slot = model.variables.get(c.suppressed)
    require(slot and slot.storage == "channel" and slot.type == model.variables[c.exchange].type
            and c.suppressed not in reply.updates,
            f"{name}: invalid suppression slot")
    require(any(a.boundary == "timeout" and a.updates.get(c.suppressed) == slot.value
                for a in model.actions.values()), f"{name}: missing timeout consumer")
    require(not any(c.suppressed in a.updates and a.boundary not in ("timeout", "discard")
                    for a in model.actions.values()), f"{name}: shared suppression slot")
    require(c.pc in reply.updates and c.exchange in reply.updates,
            f"{name}: reply must consume the candidate")
    for key, value in reply.updates.items():
        var = model.variables.get(key)
        require(var and (var.storage == "channel" or
                         (var.storage == "volatile" and value == var.value)),
                f"{name}: reply may only publish and reset local slots")
    require(any(s.action_id == c.hook.action_id for s in action.sources),
            f"{name}: unbound commit hook")


class Injected(Action):
    rule: str
    kind: str
    target: str | None = None
    site: str | None = None


def validate_site(model, name, site):
    a = model.actions.get(site.action)
    require(a is not None, f"{name}: unknown site action")
    if isinstance(site, CrashSite):
        allowed = {
            "between_commits": {"commit", "result_commit"},
            "post_commit": {"commit", "result_commit", "command_commit"},
            "post_receive": {"receive_response"},
            "post_send": {"send"},
        }
        require(a.boundary in allowed[site.kind], f"{name}: invalid crash boundary")
        return

    require(a.boundary == "send" and site.hook in a.sources, f"{name}: invalid send hook")
    timeout = model.actions.get(site.timeout)
    require(timeout and timeout.owner == a.owner and timeout.boundary == "timeout",
            f"{name}: invalid timeout")
    for key in (site.pc, site.exchange):
        var = model.variables.get(key)
        require(var and var.owner == a.owner and var.storage == "volatile",
                f"{name}: invalid local wait")
    slot = model.variables.get(site.suppressed)
    require(slot and slot.storage == "channel" and slot.type == model.variables[site.exchange].type
            and timeout.updates.get(site.suppressed) == slot.value
            and all(site.suppressed not in step.updates or step.boundary in ("timeout", "discard")
                    for step in model.actions.values()), f"{name}: invalid suppression slot")
    message = [value for k, value in a.updates.items() if model.variables[k].storage == "channel"]
    require(message == [a.updates.get(site.exchange, "$" + site.exchange)]
            and ["=", "$" + site.suppressed, "$" + site.exchange] in timeout.guards,
            f"{name}: uncorrelated timeout")
    require(site.pc in a.updates and a.updates[site.pc] != model.variables[site.pc].value
            and ["=", "$" + site.pc, a.updates[site.pc]] in timeout.guards
            and site.pc in timeout.updates and timeout.updates[site.pc] != a.updates[site.pc],
            f"{name}: missing wait or timeout exit")


def drop_request(model, name):
    site = model.sites.get(name)
    require(isinstance(site, RequestSite), f"F1 inapplicable at {name}")
    send = model.actions[site.action]
    local = {k: v for k, v in send.updates.items() if model.variables[k].storage != "channel"}
    slot = model.variables[site.suppressed]
    return "DropRequest" + name, Injected(
        rule="F1", kind=site.kind, site=name, target=site.action,
        owner=send.owner, boundary="environment", sources=[site.hook],
        guards=[*send.guards, site.condition, ["=", "$" + site.suppressed, slot.value]],
        updates={**local, site.suppressed: local.get(site.exchange, "$" + site.exchange)},
    )


def drop_response(model, name):
    commit = model.actions.get(name)
    require(commit and commit.boundary == "command_commit" and commit.candidate,
            f"F2 inapplicable at {name}")
    c = commit.candidate
    reply = model.actions[c.reply]
    cleanup = {k: v for k, v in reply.updates.items() if model.variables[k].storage == "volatile"}
    slot = model.variables[c.suppressed]
    return "DropAfter" + name, Injected(
        rule="F2", kind="post_commit_pre_reply", target=name,
        owner=commit.owner, boundary="environment", sources=[c.hook],
        guards=[*reply.guards, ["=", "$" + c.pc, commit.updates[c.pc]], c.condition,
                ["=", "$" + c.suppressed, slot.value]],
        updates={**cleanup, c.suppressed: "$" + c.exchange},
    )


def process_label(owner):
    return owner[0].upper() + owner[1:]


def crash(model, name):
    site = model.sites.get(name)
    require(isinstance(site, CrashSite), f"F3 inapplicable at {name}")
    action = model.actions[site.action]
    owner = action.owner
    guards = ["$armed" + site.action, site.condition]
    updates = {k: v.value for k, v in model.variables.items()
               if v.owner == owner and v.storage == "volatile"}
    updates["running" + process_label(owner)] = False
    # A committed handler loses its unsent reply. The caller can subsequently time out.
    if c := action.candidate:
        guards.append(["=", "$" + c.suppressed, model.variables[c.suppressed].value])
        updates[c.suppressed] = "$" + c.exchange
    return "Crash" + name, Injected(
        rule="F3", kind=site.kind, site=name, target=site.action,
        owner=owner, boundary="environment", sources=[site.hook],
        guards=guards, updates=updates,
    )


def restart(model, owner):
    hook = model.restarts.get(owner)
    label = process_label(owner)
    return Injected(
        rule="F3", kind="restart", owner=owner, boundary="environment",
        sources=[hook] if hook else [], guards=[["not", "$running" + label]],
        updates={"running" + label: True, "generation" + label: ["+", "$generation" + label, 1]},
    )


# One counter is shared by all sites of a rule. Keep the original F2 identifiers.
RULES = {
    "F1": ("requestsLeft", "requestBudget", drop_request),
    "F2": ("lossesLeft", "faultBudget", drop_response),
    "F3": ("crashesLeft", "crashBudget", crash),
}


def budgets(plan: FaultPlan | CombinedPlan):
    rules = plan.rules if isinstance(plan, CombinedPlan) else [plan]
    unique(p.rule for p in rules)
    for p in rules:
        unique(p.boundaries)
        require(bool(p.budget) == bool(p.boundaries), f"inconsistent {p.rule} budget and boundaries")
    return {p.rule: p for p in rules}


def expand(model: Model, plan: FaultPlan | CombinedPlan) -> dict[str, Injected]:
    """Generate alternatives without mutating the model or synthesizing recovery policies."""
    # Check references before the rule builders dereference slots and actions.
    for name, action in model.actions.items():
        require(action.updates.keys() <= model.variables.keys(), f"{name}: unknown update target")
        validate_candidate(model, name, action)
    for name, site in model.sites.items():
        validate_site(model, name, site)
    extra = {}
    for rule, spec in budgets(plan).items():
        counter, _, build = RULES[rule]
        for target in spec.boundaries:
            name, step = build(model, target)
            step.guards.append([">", "$" + counter, 0])
            step.updates[counter] = ["-", "$" + counter, 1]
            require(name not in extra, f"duplicate transition {name}")
            extra[name] = step
            if rule == "F3":
                extra["Restart" + process_label(step.owner)] = restart(model, step.owner)
    return extra
