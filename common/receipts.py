import json
import sqlite3

from fastapi import HTTPException

from common.contracts import Command, Context, Outcome
from common.runtime import Trial

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
    operation_id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    outcome TEXT NOT NULL
);
"""


def get_receipt(connection: sqlite3.Connection, identifier: str):
    return connection.execute(
        "SELECT payload, outcome FROM receipts WHERE operation_id = ?", (identifier,)
    ).fetchone()


def command_payload(message: Command) -> str:
    return json.dumps(message.model_dump(exclude={"attempt_id"}), sort_keys=True)


def check_replay(row: sqlite3.Row, message: Command) -> Outcome:
    if row["payload"] != command_payload(message):
        raise HTTPException(409, "operation_id was used with different business data")
    return Outcome.model_validate_json(row["outcome"])


def record(connection: sqlite3.Connection, message: Command, outcome: Outcome) -> None:
    connection.execute("INSERT INTO receipts VALUES (?, ?, ?)", (
        message.operation_id, command_payload(message), outcome.model_dump_json()
    ))


def read_receipt(trial: Trial, identifier: str, context: Context) -> Outcome | None:
    action = f"{trial.settings.service}.operation.read"
    with trial.read(action, context) as connection:
        row = get_receipt(connection, identifier)
    return Outcome.model_validate_json(row["outcome"]) if row else None
