import json
import os
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from common.config import Fault, Settings
from common.contracts import Context


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA synchronous = FULL")
    return connection


def initialize(path: Path, schema: str) -> None:
    with closing(connect(path)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(schema)


class FaultInjector:
    """The separate control database stores only occurrences and process starts."""

    def __init__(self, settings: Settings):
        self.path = settings.directory / "fault-control.sqlite3"
        self.enabled = settings.experimental
        self.plan = {
            (fault.action, fault.occurrence): fault
            for fault in settings.scenario.faults
            if fault.action.split(".", 1)[0] in (
                {settings.service, "outbox"} if settings.service == "order" else {settings.service}
            )
        }
        self.actions = {action for action, _ in self.plan}
        if self.enabled:
            initialize(self.path, """
                CREATE TABLE IF NOT EXISTS counters (
                    action TEXT PRIMARY KEY, count INTEGER NOT NULL
                );
            """)

    def increment(self, action: str) -> int:
        with closing(connect(self.path)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            with connection:
                row = connection.execute(
                    """INSERT INTO counters VALUES (?, 1)
                       ON CONFLICT(action) DO UPDATE SET count = count + 1
                       RETURNING count""", (action,)
                ).fetchone()
            return row["count"]

    def selected(self, action: str) -> tuple[int, Fault] | None:
        if action in self.actions:
            occurrence = self.increment(action)
            fault = self.plan.get((action, occurrence))
            if fault is not None:
                return occurrence, fault
        return None


class Trial:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = settings.directory / f"{settings.service}.sqlite3"
        self.process_id = str(uuid4())
        self.faults = FaultInjector(settings)

    def log(self, action: str, event: str, context: Context = Context(), **effects) -> None:
        print(json.dumps({
            "action_id": action,
            "service": self.settings.service,
            "scenario": self.settings.scenario.scenario,
            "variant": self.settings.scenario.variant,
            "process_id": self.process_id,
            "pid": os.getpid(),
            **asdict(context),
            "event": event,
            "effects": effects,
        }, ensure_ascii=False), flush=True)

    def initialize(self, schema: str) -> None:
        # Reopening a trial with another variant would change existing Sagas.
        with closing(connect(self.path)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            with connection:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS bench_config (id INTEGER PRIMARY KEY, config TEXT NOT NULL)"
                )
                config = json.dumps({
                    "experimental": self.settings.experimental,
                    **self.settings.scenario.model_dump(),
                }, sort_keys=True)
                connection.execute("INSERT OR IGNORE INTO bench_config VALUES (1, ?)", (config,))
                saved = connection.execute("SELECT config FROM bench_config WHERE id = 1").fetchone()
                if saved["config"] != config:
                    raise ValueError("use a separate data directory for a different scenario or variant")
        initialize(self.path, schema)

    def start(self) -> None:
        number = self.faults.increment("$process_start") if self.faults.enabled else 1
        action = f"{self.settings.service}.process.start"
        self.log(action, "process_restarted" if number > 1 else "process_started", start=number)
        self.point(action, Context())

    def point(self, action: str, context: Context) -> Fault | None:
        selected = self.faults.selected(action)
        if selected is None:
            return None
        occurrence, fault = selected
        self.log(action, "fault_triggered", context, type=fault.type, occurrence=occurrence,
                 delay_seconds=fault.delay_seconds)
        if fault.type == "crash":
            os._exit(87)
        return fault

    @contextmanager
    def read(self, action: str, context: Context = Context()):
        with closing(connect(self.path)) as connection:
            self.log(action, "local_read", context)
            self.point(action, context)
            yield connection

    @contextmanager
    def transaction(self, action: str, context: Context = Context()):
        """A synchronous local transaction. All callers leave it before doing HTTP."""
        effects = {}
        with closing(connect(self.path)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                self.log(f"{action}.begin", "transaction_started", context)
                self.point(f"{action}.begin", context)
                yield connection, effects
                self.point(f"{action}.before_commit", context)
                connection.commit()
            except BaseException:
                connection.rollback()
                self.log(f"{action}.rollback", "transaction_rolled_back", context)
                self.point(f"{action}.rollback", context)
                raise
            self.point(f"{action}.after_commit", context)
            self.log(action, "transaction_committed", context, **effects)

    @contextmanager
    def snapshot(self, action: str, context: Context = Context()):
        with self.read(action, context) as connection:
            connection.execute("BEGIN")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
