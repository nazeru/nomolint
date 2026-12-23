from common.contracts import Context, Outcome, REMOTE, Step, operation_id
from common.runtime import Trial
from common.transport import Transport, new_attempt
from services.order.repository import Orders


class Saga:
    def __init__(self, trial: Trial, orders: Orders, transport: Transport):
        self.trial = trial
        self.orders = orders
        self.transport = transport
        self.policy = trial.settings.policy

    async def advance(self, order: dict) -> bool:
        step = Step(order["phase"])
        context = Context(order["saga_id"], order["order_id"], operation_id(order["saga_id"], step))
        if step == Step.CONFIRM:
            self.confirm(order, context)
            return True
        if step == Step.CANCEL:
            self.orders.transition("order.cancel.commit", order, context,
                                   status="CANCELLED", phase=Step.DONE, reason=order["reason"])
            return True
        if step == Step.DONE:
            return False

        service = REMOTE[step]
        if step in (Step.REFUND, Step.RELEASE):
            self.trial.log("order.compensation.start", "compensation_started", context, step=step)
            self.trial.point("order.compensation.start", context)

        if self.policy.recovery == "reconcile":
            lookup = await self.transport.lookup(service, new_attempt(context))
            if lookup.failure:
                return False
            if lookup.outcome is not None:
                self.settle(order, step, lookup.context, lookup.outcome)
                return True

        context = new_attempt(context)
        if order["dispatches"]:
            self.trial.log("order.retry", "retry_attempt", context, dispatch=order["dispatches"] + 1)
            self.trial.point("order.retry", context)
        self.orders.prepare_dispatch(order, context)
        if self.policy.recovery == "outbox":
            self.trial.log("outbox.dispatch.send", "dispatch_attempt", context, step=step)
            self.trial.point("outbox.dispatch.send", context)
        result = await self.transport.command(service, step, order, context)
        if result.outcome is not None:
            self.settle(order, step, result.context, result.outcome)
            return True
        if self.policy.assume_timeout_failed and result.failure == "timeout" and step in (
            Step.RESERVE, Step.CHARGE
        ):
            self.trial.log("order.timeout.assume_failure", "timeout_assumed_failed", result.context)
            self.trial.point("order.timeout.assume_failure", result.context)
            rejected = Outcome(operation_id=context.operation_id, accepted=False, reason="assumed_timeout")
            self.settle(order, step, result.context, rejected)
            return True
        return False

    def confirm(self, order: dict, context: Context) -> None:
        if not order["reject_confirmation"]:
            self.orders.transition("order.confirm.commit", order, context,
                                   status="CONFIRMED", phase=Step.DONE, reason=None)
            return
        next_step = Step.REFUND if self.policy.refund_on_rejection else Step.RELEASE
        self.orders.transition("order.confirm.reject.commit", order, context,
                               status="COMPENSATING", phase=next_step, reason="confirmation_rejected")

    def settle(self, order: dict, step: Step, context: Context, outcome: Outcome) -> None:
        if step == Step.RESERVE:
            status = "PENDING" if outcome.accepted else "COMPENSATING"
            next_step = Step.CHARGE if outcome.accepted else Step.CANCEL
        elif step == Step.CHARGE:
            status = "PENDING" if outcome.accepted else "COMPENSATING"
            next_step = Step.CONFIRM if outcome.accepted else Step.RELEASE
        else:
            if not outcome.accepted:
                raise RuntimeError(f"unexpected negative acknowledgement of {step}")
            status = "COMPENSATING"
            next_step = Step.RELEASE if step == Step.REFUND else Step.CANCEL
        self.orders.transition(
            f"order.{step}.result.commit", order, context, status=status, phase=next_step,
            reason=outcome.reason or order["reason"], settled_remote=True,
        )
