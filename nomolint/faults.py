"""F2 on a fresh commit with a pending local response candidate."""
from .ir import Action, FaultPlan, Model, require, unique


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
    require(not any(c.suppressed in a.updates and a.boundary != "timeout"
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


def expand(model: Model, plan: FaultPlan) -> dict[str, Action]:
    """Return additional transitions only. Preserve the original reply and all durable data."""
    unique(plan.boundaries)
    require(bool(plan.budget) == bool(plan.boundaries), "inconsistent F2 budget and boundaries")
    extra = {}
    for name in plan.boundaries:
        commit = model.actions.get(name)
        require(commit and commit.boundary == "command_commit" and commit.candidate,
                f"F2 inapplicable at {name}")
        c = commit.candidate
        reply = model.actions[c.reply]
        cleanup = {k: v for k, v in reply.updates.items() if model.variables[k].storage == "volatile"}
        slot = model.variables[c.suppressed]
        extra["DropAfter" + name] = Action(
            owner=commit.owner, boundary="environment", sources=[c.hook],
            guards=[*reply.guards, ["=", "$" + c.pc, commit.updates[c.pc]], c.condition,
                    ["=", "$" + c.suppressed, slot.value], [">", "$lossesLeft", 0]],
            updates={**cleanup, c.suppressed: "$" + c.exchange,
                     "lossesLeft": ["-", "$lossesLeft", 1]},
        )
    return extra
