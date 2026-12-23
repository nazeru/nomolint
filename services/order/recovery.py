import asyncio

from common.contracts import Context, Step, operation_id
from services.order import outbox
from services.order.repository import Orders
from services.order.saga import Saga


async def direct(saga: Saga, order: dict) -> None:
    while order["phase"] != Step.DONE:
        if not await saga.advance(order):
            await asyncio.sleep(saga.trial.settings.poll_interval)
        order = saga.orders.get(order["order_id"])


async def recover(orders: Orders, saga: Saga) -> None:
    trial = orders.trial
    use_outbox = orders.policy.recovery == "outbox"
    while True:
        pending = outbox.pending(trial) if use_outbox else orders.unfinished()
        for order in pending:
            identifier = operation_id(order["saga_id"], Step(order["phase"]))
            context = Context(order["saga_id"], order["order_id"], identifier)
            trial.log("order.recovery.resume", "recovery_attempt", context, phase=order["phase"],
                      strategy=orders.policy.recovery)
            trial.point("order.recovery.resume", context)
            await saga.advance(order)
        await asyncio.sleep(trial.settings.poll_interval)
