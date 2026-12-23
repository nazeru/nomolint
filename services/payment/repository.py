import sqlite3

from fastapi import HTTPException

from common import receipts
from common.contracts import AccountSeed, Command, Context, Outcome, Step, operation_id
from common.runtime import Trial

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY,
    balance INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS charges (
    effect_id INTEGER PRIMARY KEY,
    saga_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    account_id TEXT NOT NULL REFERENCES accounts(account_id),
    amount INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS charge_operation ON charges(operation_id);
CREATE INDEX IF NOT EXISTS charge_order ON charges(order_id);
CREATE TABLE IF NOT EXISTS refunds (
    effect_id INTEGER PRIMARY KEY,
    saga_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    charge_effect_id INTEGER NOT NULL REFERENCES charges(effect_id),
    account_id TEXT NOT NULL REFERENCES accounts(account_id),
    amount INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS refund_order ON refunds(order_id);
CREATE INDEX IF NOT EXISTS refund_charge ON refunds(charge_effect_id);
"""


class Payment:
    def __init__(self, trial: Trial):
        self.trial = trial

    def initialize(self):
        self.trial.initialize(SCHEMA + receipts.SCHEMA)

    def seed(self, account: AccountSeed):
        with self.trial.transaction("payment.account.seed.commit") as (connection, effects):
            try:
                connection.execute("INSERT INTO accounts VALUES (?, ?)", (account.account_id, account.balance))
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "account already initialized") from error
            effects.update(account.model_dump())

    def receipt(self, identifier: str, context: Context):
        return receipts.read_receipt(self.trial, identifier, context)

    def apply(self, step: Step, command: Command, context: Context) -> tuple[Outcome, bool]:
        use_receipt = step != Step.CHARGE or self.trial.settings.policy.idempotent_charge
        with self.trial.transaction(f"payment.{step}.commit", context) as (connection, effects):
            if use_receipt:
                saved = receipts.get_receipt(connection, command.operation_id)
                if saved:
                    effects["deduplicated"] = True
                    return receipts.check_replay(saved, command), False
            if step == Step.CHARGE:
                reason = self.charge(connection, command, effects)
            else:
                self.refund(connection, command, effects)
                reason = None
            outcome = Outcome(operation_id=command.operation_id, accepted=reason is None, reason=reason)
            if effects:
                self.trial.log(f"payment.{step}.effect", "effect_written", context, **effects)
                self.trial.point(f"payment.{step}.effect", context)
            if use_receipt:
                receipts.record(connection, command, outcome)
            effects.update(accepted=outcome.accepted, reason=reason, receipt=use_receipt)
        return outcome, True

    @staticmethod
    def charge(connection: sqlite3.Connection, command: Command, effects: dict) -> str | None:
        row = connection.execute(
            "SELECT balance FROM accounts WHERE account_id = ?", (command.account_id,)
        ).fetchone()
        if row is None or row["balance"] < command.amount:
            return "insufficient_funds"
        balance = row["balance"] - command.amount
        connection.execute(
            "UPDATE accounts SET balance = ? WHERE account_id = ?", (balance, command.account_id)
        )
        inserted = connection.execute(
            """INSERT INTO charges (saga_id, order_id, operation_id, account_id, amount)
               VALUES (?, ?, ?, ?, ?)""",
            (command.saga_id, command.order_id, command.operation_id, command.account_id, command.amount)
        )
        effects.update(effect_id=inserted.lastrowid, payment_status="PAID",
                       account_id=command.account_id, amount=command.amount, balance=balance)
        return None

    @staticmethod
    def refund(connection: sqlite3.Connection, command: Command, effects: dict) -> None:
        charges = connection.execute(
            """SELECT c.effect_id, c.account_id, c.amount FROM charges c
               WHERE c.order_id = ? AND c.operation_id = ?
                 AND NOT EXISTS (SELECT 1 FROM refunds r WHERE r.charge_effect_id = c.effect_id)
               ORDER BY c.effect_id""",
            (command.order_id, operation_id(command.saga_id, Step.CHARGE))
        ).fetchall()
        refund_ids = []
        for charge in charges:
            connection.execute(
                "UPDATE accounts SET balance = balance + ? WHERE account_id = ?",
                (charge["amount"], charge["account_id"])
            )
            inserted = connection.execute(
                """INSERT INTO refunds (saga_id, order_id, operation_id, charge_effect_id, account_id, amount)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (command.saga_id, command.order_id, command.operation_id, charge["effect_id"],
                 charge["account_id"], charge["amount"])
            )
            refund_ids.append(inserted.lastrowid)
        if refund_ids:
            effects.update(payment_status="REFUNDED", refund_ids=refund_ids,
                           charge_effect_ids=[charge["effect_id"] for charge in charges],
                           amount=sum(charge["amount"] for charge in charges))

    def snapshot(self, order_id: str | None = None) -> dict:
        context = Context(order_id=order_id)
        with self.trial.snapshot("payment.state.read", context) as connection:
            if order_id is None:
                return {
                    "accounts": [dict(row) for row in connection.execute(
                        "SELECT * FROM accounts ORDER BY account_id"
                    )],
                    "charges": [dict(row) for row in connection.execute("SELECT * FROM charges ORDER BY effect_id")],
                    "refunds": [dict(row) for row in connection.execute("SELECT * FROM refunds ORDER BY effect_id")],
                }
            return {
                "charges": [dict(row) for row in connection.execute(
                    "SELECT * FROM charges WHERE order_id = ? ORDER BY effect_id", (order_id,)
                )],
                "refunds": [dict(row) for row in connection.execute(
                    "SELECT * FROM refunds WHERE order_id = ? ORDER BY effect_id", (order_id,)
                )],
            }
