import json
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest

from observer.__main__ import capture
from observer.invariants import evaluate

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Experiment:
    status: str = "CONFIRMED"
    phase: str = "done"
    stock: int = 10
    balance: int = 10_000
    reject_confirmation: bool = False
    available: int = 8
    remaining_balance: int = 9_000
    charges: int = 1
    refunds: int = 0
    active_reservations: int = 1
    dead_service: str | None = None
    refund_committed_before_restart: bool = False
    creation_lost: bool = False
    outbox_statuses: tuple[str, ...] | None = None
    violations: tuple[str, ...] = ()
    trace: dict[str, tuple[str, ...]] = field(default_factory=dict)


EXPERIMENTS = {
    "01-happy": Experiment(trace={
        "order": ("order.create.commit", "order.reserve.result.commit", "order.charge.result.commit",
                  "order.confirm.commit"),
    }),
    "02-no-stock": Experiment(
        status="CANCELLED", stock=1, available=1, remaining_balance=10_000,
        charges=0, active_reservations=0,
        trace={"order": ("order.reserve.result.commit", "order.cancel.commit")}),
    "03-no-funds": Experiment(
        status="CANCELLED", balance=500, available=10, remaining_balance=500,
        charges=0, active_reservations=0,
        trace={"order": ("order.charge.result.commit", "order.release.result.commit", "order.cancel.commit")}),
    "04-compensate": Experiment(
        status="CANCELLED", reject_confirmation=True, available=10, remaining_balance=10_000,
        refunds=1, active_reservations=0,
        trace={"order": ("order.confirm.reject.commit", "order.refund.result.commit",
                         "order.release.result.commit", "order.cancel.commit")}),
    "05-no-retry": Experiment(
        status="PENDING", phase="reserve", available=10, remaining_balance=10_000, charges=0,
        active_reservations=0, outbox_statuses=("CLAIMED",),
        trace={"order": ("order.inventory.send|fault_triggered", "order.inventory.timeout")}),
    "06-double-charge": Experiment(
        remaining_balance=8_000, charges=2, violations=("INV-03",),
        trace={"order": ("order.payment.timeout", "order.retry", "order.charge.result.commit"),
               "payment": ("payment.charge.commit", "payment.charge.commit|fault_triggered",
                           "payment.charge.commit")}),
    "07-no-recovery": Experiment(
        status="PENDING", phase="reserve", available=10, remaining_balance=10_000, charges=0,
        active_reservations=0, dead_service="order", creation_lost=True,
        trace={"order": ("order.create.commit.after_commit|fault_triggered", "order.process.start|process_restarted")}),
    "08-non-atomic-outbox": Experiment(
        status="PENDING", phase="reserve", available=10, remaining_balance=10_000, charges=0,
        active_reservations=0, dead_service="order", creation_lost=True, outbox_statuses=(),
        trace={"order": ("order.create.commit", "order.create.between_order_and_outbox|fault_triggered",
                         "order.process.start|process_restarted")}),
    "09-premature-outbox": Experiment(
        status="PENDING", phase="reserve", available=10, remaining_balance=10_000, charges=0,
        active_reservations=0, outbox_statuses=("DONE",),
        trace={"order": ("order.dispatch.commit", "order.inventory.send|fault_triggered", "order.inventory.timeout")}),
    "10-incomplete-compensation": Experiment(
        status="CANCELLED", reject_confirmation=True, available=10, active_reservations=0,
        violations=("INV-05",),
        trace={"order": ("order.confirm.reject.commit", "order.release.result.commit", "order.cancel.commit")}),
    "11-outbox-recovery": Experiment(
        dead_service="order", outbox_statuses=("DONE", "DONE"),
        trace={"order": ("order.payment.response|fault_triggered", "order.process.start|process_restarted",
                         "order.retry", "order.charge.result.commit", "order.confirm.commit")}),
    "12-reconciliation": Experiment(
        dead_service="payment",
        trace={"payment": ("payment.charge.commit.after_commit|fault_triggered",
                           "payment.process.start|process_restarted", "payment.operation.response"),
               "order": ("order.payment.unavailable", "order.reconcile.response", "order.charge.result.commit",
                         "order.confirm.commit")}),
    "13-timeout-as-failure": Experiment(
        status="CANCELLED", available=10, active_reservations=0, violations=("INV-05",),
        trace={"order": ("order.payment.timeout", "order.timeout.assume_failure",
                         "order.release.result.commit", "order.cancel.commit")}),
    "14-duplicate-delivery": Experiment(
        trace={"order": ("order.payment.send|fault_triggered", "order.payment.duplicate", "order.confirm.commit"),
               "payment": ("payment.charge.commit", "payment.charge.commit")}),
    "15-delayed-response": Experiment(
        trace={"order": ("order.payment.timeout", "order.retry", "order.confirm.commit"),
               "payment": ("payment.charge.before_response|fault_triggered", "payment.charge.commit")}),
    "16-crash-before-commit": Experiment(
        dead_service="inventory",
        trace={"inventory": ("inventory.reserve.effect", "inventory.reserve.commit.before_commit|fault_triggered",
                             "inventory.process.start|process_restarted", "inventory.reserve.commit"),
               "order": ("order.inventory.unavailable", "order.retry", "order.confirm.commit")}),
    "17-compensation-recovery": Experiment(
        status="CANCELLED", reject_confirmation=True, available=10, remaining_balance=10_000,
        refunds=1, active_reservations=0, dead_service="order", refund_committed_before_restart=True,
        trace={"order": ("order.confirm.reject.commit", "outbox.dispatch.before_done|fault_triggered",
                         "order.process.start|process_restarted", "order.retry", "order.refund.result.commit",
                         "order.release.result.commit", "order.cancel.commit")}),
    "18-atomic-outbox": Experiment(
        dead_service="order", creation_lost=True, outbox_statuses=("DONE", "DONE"),
        trace={"order": ("outbox.intent.persist", "order.create.commit.after_commit|fault_triggered",
                         "order.process.start|process_restarted", "order.reserve.result.commit",
                         "order.confirm.commit")}),
    "19-reconcile-refund": Experiment(
        status="CANCELLED", reject_confirmation=True, available=10, remaining_balance=10_000,
        refunds=1, active_reservations=0,
        trace={"payment": ("payment.refund.commit", "payment.refund.before_response|fault_triggered",
                           "payment.operation.response"),
               "order": ("order.payment.timeout", "order.refund.result.commit",
                         "order.release.result.commit", "order.cancel.commit")}),
    "20-volatile-retry": Experiment(
        trace={"order": ("order.inventory.send|fault_triggered", "order.inventory.timeout", "order.retry",
                         "order.reserve.result.commit", "order.confirm.commit")}),
}


def listen_ports(services):
    sockets = []
    try:
        for _ in services:
            listener = socket.socket()
            sockets.append(listener)
            listener.bind(("127.0.0.1", 0))
        return {service: sock.getsockname()[1] for service, sock in zip(services, sockets)}
    finally:
        for listener in sockets:
            listener.close()


class Bench:
    def __init__(self, directory: Path, scenario: str):
        self.directory = directory
        self.scenario_path = ROOT / "scenarios" / f"{scenario}.json"
        self.scenario = json.loads(self.scenario_path.read_text(encoding="utf-8"))
        self.ports = listen_ports(("inventory", "payment", "order"))
        self.urls = {service: f"http://127.0.0.1:{port}" for service, port in self.ports.items()}
        self.processes = {}
        self.client = httpx.Client(timeout=6, trust_env=False)

    def start(self, service):
        environment = {
            **os.environ,
            "BENCH_DATA_DIR": str(self.directory / service),
            "BENCH_EXPERIMENTAL": "1",
            "BENCH_SCENARIO": str(self.scenario_path),
            "BENCH_HTTP_TIMEOUT": "0.5",
            "BENCH_POLL_INTERVAL": "0.045",
            "INVENTORY_URL": self.urls["inventory"],
            "PAYMENT_URL": self.urls["payment"],
            "PYTHONIOENCODING": "utf-8",
        }
        with self.log_path(service).open("ab") as out:
            self.processes[service] = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", f"services.{service}.api:create_app", "--factory",
                 "--port", str(self.ports[service]), "--no-access-log", "--log-level", "warning"],
                env=environment, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
            )

    def log_path(self, service):
        return self.directory / f"{service}.jsonl"

    def records(self, service, action=None, event=None):
        lines = self.log_path(service).read_text(encoding="utf-8", errors="replace").splitlines()
        records = []
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if (action is None or record["action_id"] == action) and (event is None or record["event"] == event):
                records.append(record)
        return records

    def request(self, method, service, path, **kwargs):
        response = self.client.request(method, f"{self.urls[service]}{path}", **kwargs)
        response.raise_for_status()
        return response

    def ready(self, service):
        def healthy():
            process = self.processes[service]
            if process.poll() is not None:
                pytest.fail(f"{service} exited with {process.returncode}:\n{self.log_path(service).read_text()}")
            try:
                return self.request("GET", service, "/health", timeout=0.2).json()
            except httpx.RequestError:
                return None

        assert eventually(healthy)["variant"] == self.scenario["variant"]

    def __enter__(self):
        try:
            for service in self.ports:
                self.start(service)
            for service in self.ports:
                self.ready(service)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.client.close()
        for process in self.processes.values():
            if process.poll() is None:
                process.terminate()
        for process in self.processes.values():
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=4)


def eventually(check, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.035)
    pytest.fail("condition was not observed before the experiment deadline")


def check_trace(records, expected):
    remaining = iter(records)
    for token in expected:
        action, _, event = token.partition("|")
        assert any(
            item["action_id"] == action and (not event or item["event"] == event)
            for item in remaining
        ), f"missing {token} in expected local order {expected}"


@pytest.mark.parametrize("name", EXPERIMENTS)
def test_experiment(tmp_path, name):
    setup = EXPERIMENTS[name]
    with Bench(tmp_path, name) as bench:
        bench.request("POST", "inventory", "/lab/stock", json={"sku": "book", "available": setup.stock})
        bench.request("POST", "payment", "/lab/accounts",
                      json={"account_id": "alice", "balance": setup.balance})
        request = {"sku": "book", "quantity": 2, "account_id": "alice", "amount": 1000,
                   "reject_confirmation": setup.reject_confirmation}
        if setup.creation_lost:
            with pytest.raises((httpx.RemoteProtocolError, httpx.ReadError)):
                bench.request("POST", "order", "/orders", json=request)
        else:
            assert bench.request("POST", "order", "/orders", json=request).status_code == 202

        if setup.dead_service:
            service = setup.dead_service
            assert bench.processes[service].wait(timeout=10) == 87
            if setup.refund_committed_before_restart:
                remote = bench.request("GET", "payment", "/state").json()
                assert len(remote["refunds"]) == 1
            bench.start(service)
            bench.ready(service)

        def durable_order():
            orders = bench.request("GET", "order", "/state").json()["orders"]
            if len(orders) == 1 and orders[0]["status"] == setup.status:
                return orders[0]
            return None

        if setup.status == "PENDING":
            # An observation window for a stalled experiment, never a proof of liveness.
            end = time.monotonic() + 0.7
            while time.monotonic() < end:
                order = durable_order()
                assert order is not None and order["phase"] == setup.phase
                time.sleep(0.05)
        order = eventually(durable_order)
        assert order["phase"] == setup.phase
        state = capture(bench.client, bench.urls)
        assert state["inventory"]["stock"] == [{"sku": "book", "available": setup.available}]
        assert state["payment"]["accounts"] == [{"account_id": "alice", "balance": setup.remaining_balance}]
        assert len(state["payment"]["charges"]) == setup.charges
        assert len(state["payment"]["refunds"]) == setup.refunds
        assert sum(row["status"] == "ACTIVE" for row in state["inventory"]["reservations"]) == setup.active_reservations
        assert tuple(item.invariant for item in evaluate(**state)) == setup.violations
        if bench.scenario["variant"] in {"V1", "V9"}:
            assert "outbox" not in state["order"]
        if setup.outbox_statuses is not None:
            assert tuple(row["status"] for row in state["order"]["outbox"]) == setup.outbox_statuses

        for service, expected in setup.trace.items():
            check_trace(bench.records(service), expected)
        for fault in bench.scenario["faults"]:
            service = fault["action"].split(".")[0]
            service = "order" if service == "outbox" else service
            events = bench.records(service, fault["action"], "fault_triggered")
            assert [(e["effects"]["type"], e["effects"]["occurrence"]) for e in events] == [
                (fault["type"], fault["occurrence"]),
            ]

        check_attempts(bench, name)
        if name in {"01-happy", "06-double-charge"}:
            observer = subprocess.run(
                [sys.executable, "-m", "observer",
                 "--order", bench.urls["order"], "--inventory", bench.urls["inventory"],
                 "--payment", bench.urls["payment"]],
                cwd=ROOT, capture_output=True, encoding="utf-8", timeout=10,
            )
            assert observer.returncode == bool(setup.violations), observer.stderr
            assert tuple(row["invariant"] for row in json.loads(observer.stdout)["violations"]) == setup.violations


def check_attempts(bench, name):
    if name in {"05-no-retry", "07-no-recovery", "08-non-atomic-outbox", "09-premature-outbox"}:
        assert bench.records("inventory", "inventory.reserve.receive") == []
        assert bench.records("order", "order.retry") == []
    if name in {"06-double-charge", "11-outbox-recovery", "14-duplicate-delivery", "15-delayed-response"}:
        attempts = bench.records("payment", "payment.charge.receive")
        assert len(attempts) == 2
        assert len({row["operation_id"] for row in attempts}) == 1
        assert len({row["attempt_id"] for row in attempts}) == 2
        assert len({row["request_id"] for row in attempts}) == 2
        receipts = bench.records("payment", "payment.charge.commit", "transaction_committed")
        assert sum(row["effects"].get("deduplicated", False) for row in receipts) == (name != "06-double-charge")
        received = bench.records("order", "order.payment.response", "response_received")
        sent = bench.records("payment", "payment.charge.response", "response_sending")
        assert {(r["request_id"], r["response_id"]) for r in received} <= {
            (r["request_id"], r["response_id"]) for r in sent
        }
    if name == "15-delayed-response":
        fault = bench.records("payment", "payment.charge.before_response", "fault_triggered")[0]
        assert eventually(lambda: [
            row for row in bench.records("payment", "payment.charge.response", "response_sending")
            if row["response_id"] == fault["response_id"]
        ])
        assert all(row["response_id"] != fault["response_id"] for row in
                   bench.records("order", "order.payment.response", "response_received"))
    if name in {"12-reconciliation", "19-reconcile-refund"}:
        step = "charge" if name == "12-reconciliation" else "refund"
        assert len(bench.records("payment", f"payment.{step}.receive")) == 1
        observations = bench.records("payment", "payment.operation.response", "response_sending")
        assert any(row["operation_id"].endswith(f":{step}") and row["effects"]["known"]
                   for row in observations)
