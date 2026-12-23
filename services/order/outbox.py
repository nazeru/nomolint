from sqlite3 import Connection

from common.contracts import Context, REMOTE, Step, operation_id
from common.runtime import Trial

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    operation_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    step TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS outbox_order_step ON outbox(order_id, step);
"""


def persist(trial: Trial, connection: Connection, order: dict, step: Step) -> None:
    if step not in REMOTE:
        return
    identifier = operation_id(order["saga_id"], step)
    context = Context(order["saga_id"], order["order_id"], identifier)
    connection.execute(
        "INSERT INTO outbox VALUES (?, ?, ?, 'READY')", (identifier, order["order_id"], step)
    )
    trial.log("outbox.intent.persist", "intent_written", context, step=step, status="READY")
    trial.point("outbox.intent.persist", context)


def pending(trial: Trial) -> list[dict]:
    with trial.read("outbox.pending.read") as connection:
        return [dict(row) for row in connection.execute(
            """SELECT o.* FROM orders o
               LEFT JOIN outbox b ON b.order_id = o.order_id AND b.step = o.phase
               WHERE o.phase IN ('confirm', 'cancel') OR b.status = 'READY'
               ORDER BY o.rowid"""
        )]


def mark(trial: Trial, connection: Connection, context: Context, status: str) -> None:
    if status == "DONE":
        trial.point("outbox.dispatch.before_done", context)
    cursor = connection.execute(
        "UPDATE outbox SET status = ? WHERE operation_id = ?", (status, context.operation_id)
    )
    if cursor.rowcount != 1:
        raise RuntimeError("outbox command disappeared")
