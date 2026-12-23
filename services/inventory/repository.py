import sqlite3

from fastapi import HTTPException

from common import receipts
from common.contracts import Command, Context, Outcome, Step, StockSeed, operation_id
from common.runtime import Trial

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    sku TEXT PRIMARY KEY,
    available INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    effect_id INTEGER PRIMARY KEY,
    saga_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    sku TEXT NOT NULL REFERENCES stock(sku),
    quantity INTEGER NOT NULL,
    status TEXT NOT NULL,
    release_operation_id TEXT
);
CREATE INDEX IF NOT EXISTS reservation_operation ON reservations(operation_id);
CREATE INDEX IF NOT EXISTS reservation_order ON reservations(order_id);
"""


class Inventory:
    def __init__(self, trial: Trial):
        self.trial = trial

    def initialize(self):
        self.trial.initialize(SCHEMA + receipts.SCHEMA)

    def seed(self, stock: StockSeed):
        with self.trial.transaction("inventory.stock.seed.commit") as (connection, effects):
            try:
                connection.execute("INSERT INTO stock VALUES (?, ?)", (stock.sku, stock.available))
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "stock already initialized") from error
            effects.update(stock.model_dump())

    def receipt(self, identifier: str, context: Context):
        return receipts.read_receipt(self.trial, identifier, context)

    def apply(self, step: Step, command: Command, context: Context) -> tuple[Outcome, bool]:
        with self.trial.transaction(f"inventory.{step}.commit", context) as (connection, effects):
            saved = receipts.get_receipt(connection, command.operation_id)
            if saved:
                effects["deduplicated"] = True
                return receipts.check_replay(saved, command), False
            if step == Step.RESERVE:
                reason = self.reserve(connection, command, effects)
            else:
                self.release(connection, command, effects)
                reason = None
            outcome = Outcome(operation_id=command.operation_id, accepted=reason is None, reason=reason)
            if effects:
                self.trial.log(f"inventory.{step}.effect", "effect_written", context, **effects)
                self.trial.point(f"inventory.{step}.effect", context)
            receipts.record(connection, command, outcome)
            effects.update(accepted=outcome.accepted, reason=reason, receipt=True)
        return outcome, True

    @staticmethod
    def reserve(connection: sqlite3.Connection, command: Command, effects: dict) -> str | None:
        row = connection.execute(
            "SELECT available FROM stock WHERE sku = ?", (command.sku,)
        ).fetchone()
        if row is None or row["available"] < command.quantity:
            return "insufficient_stock"
        available = row["available"] - command.quantity
        connection.execute("UPDATE stock SET available = ? WHERE sku = ?", (available, command.sku))
        inserted = connection.execute(
            """INSERT INTO reservations (saga_id, order_id, operation_id, sku, quantity, status)
               VALUES (?, ?, ?, ?, ?, 'ACTIVE')""",
            (command.saga_id, command.order_id, command.operation_id, command.sku, command.quantity)
        )
        effects.update(effect_id=inserted.lastrowid, reservation_status="ACTIVE",
                       sku=command.sku, quantity=command.quantity, available=available)
        return None

    @staticmethod
    def release(connection: sqlite3.Connection, command: Command, effects: dict) -> None:
        rows = connection.execute(
            """SELECT effect_id, sku, quantity FROM reservations
               WHERE order_id = ? AND operation_id = ? AND status = 'ACTIVE'
               ORDER BY effect_id""",
            (command.order_id, operation_id(command.saga_id, Step.RESERVE))
        ).fetchall()
        for row in rows:
            connection.execute(
                "UPDATE stock SET available = available + ? WHERE sku = ?", (row["quantity"], row["sku"])
            )
            connection.execute(
                "UPDATE reservations SET status = 'RELEASED', release_operation_id = ? WHERE effect_id = ?",
                (command.operation_id, row["effect_id"])
            )
        if rows:
            effects.update(reservation_status="RELEASED", effect_ids=[row["effect_id"] for row in rows],
                           quantity=sum(row["quantity"] for row in rows))

    def reservations(self, order_id: str) -> list[dict]:
        with self.trial.read("inventory.reservations.read", Context(order_id=order_id)) as connection:
            return [dict(row) for row in connection.execute(
                "SELECT * FROM reservations WHERE order_id = ? ORDER BY effect_id", (order_id,)
            )]

    def snapshot(self) -> dict:
        with self.trial.snapshot("inventory.state.read") as connection:
            return {
                "stock": [dict(row) for row in connection.execute("SELECT * FROM stock ORDER BY sku")],
                "reservations": [dict(row) for row in connection.execute(
                    "SELECT * FROM reservations ORDER BY effect_id"
                )],
            }
