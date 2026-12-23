from common.contracts import Context, OrderRequest, Step, operation_id
from common.runtime import Trial
from services.order import outbox

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    saga_id TEXT NOT NULL UNIQUE,
    sku TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    account_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    reject_confirmation INTEGER NOT NULL,
    status TEXT NOT NULL,
    phase TEXT NOT NULL,
    dispatches INTEGER NOT NULL,
    reason TEXT
);
"""


class Orders:
    def __init__(self, trial: Trial):
        self.trial = trial
        self.policy = trial.settings.policy

    def initialize(self):
        schema = SCHEMA + outbox.SCHEMA if self.policy.recovery == "outbox" else SCHEMA
        self.trial.initialize(schema)

    def create(self, request: OrderRequest, context: Context) -> dict:
        order = {
            "order_id": context.order_id, "saga_id": context.saga_id, **request.model_dump(),
            "status": "PENDING", "phase": Step.RESERVE, "dispatches": 0, "reason": None,
        }
        with self.trial.transaction("order.create.commit", context) as (connection, effects):
            connection.execute(
                """INSERT INTO orders VALUES
                   (:order_id, :saga_id, :sku, :quantity, :account_id, :amount,
                    :reject_confirmation, :status, :phase, :dispatches, :reason)""", order
            )
            if self.policy.recovery == "outbox" and self.policy.atomic_creation:
                outbox.persist(self.trial, connection, order, Step.RESERVE)
            effects.update(status=order["status"], phase=order["phase"])
        if self.policy.recovery == "outbox" and not self.policy.atomic_creation:
            self.trial.point("order.create.between_order_and_outbox", context)
            reserve = context.updated(operation_id=operation_id(order["saga_id"], Step.RESERVE))
            with self.trial.transaction("outbox.intent.commit", reserve) as (connection, effects):
                outbox.persist(self.trial, connection, order, Step.RESERVE)
                effects.update(status="READY", step=Step.RESERVE)
        return order

    def get(self, order_id: str) -> dict | None:
        with self.trial.read("order.order.read", Context(order_id=order_id)) as connection:
            row = connection.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            return dict(row) if row else None

    def unfinished(self) -> list[dict]:
        with self.trial.read("order.recovery.read") as connection:
            return [dict(row) for row in connection.execute(
                "SELECT * FROM orders WHERE phase <> 'done' ORDER BY rowid"
            )]

    def prepare_dispatch(self, order: dict, context: Context) -> None:
        with self.trial.transaction("order.dispatch.commit", context) as (connection, effects):
            cursor = connection.execute(
                "UPDATE orders SET dispatches = dispatches + 1 WHERE order_id = ? AND phase = ?",
                (order["order_id"], order["phase"])
            )
            if cursor.rowcount != 1:
                raise RuntimeError("phase changed before dispatch")
            effects["dispatches"] = order["dispatches"] + 1
            if self.policy.dispatch == "once":
                outbox.mark(self.trial, connection, context, "CLAIMED")
                effects["outbox_status"] = "CLAIMED"
            elif self.policy.dispatch == "premature_done":
                outbox.mark(self.trial, connection, context, "DONE")
                effects["outbox_status"] = "DONE"

    def transition(self, action: str, order: dict, context: Context, *,
                   status: str, phase: Step, reason: str | None, settled_remote: bool = False):
        with self.trial.transaction(action, context) as (connection, effects):
            cursor = connection.execute(
                """UPDATE orders SET status = ?, phase = ?, reason = ?, dispatches = 0
                   WHERE order_id = ? AND phase = ?""",
                (status, phase, reason, order["order_id"], order["phase"])
            )
            if cursor.rowcount != 1:
                raise RuntimeError("phase changed before result persistence")
            if self.policy.recovery == "outbox":
                if settled_remote:
                    outbox.mark(self.trial, connection, context, "DONE")
                    effects["outbox_status"] = "DONE"
                outbox.persist(self.trial, connection, order, phase)
            effects.update(status=status, phase=phase, reason=reason)

    def snapshot(self) -> dict:
        with self.trial.snapshot("order.state.read") as connection:
            state = {"orders": [dict(row) for row in connection.execute(
                "SELECT * FROM orders ORDER BY rowid"
            )]}
            if self.policy.recovery == "outbox":
                state["outbox"] = [dict(row) for row in connection.execute(
                    "SELECT * FROM outbox ORDER BY rowid"
                )]
            return state
