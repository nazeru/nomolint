"""Focused process-level comparisons for branches outside the existing suite."""

import importlib.util
import tempfile
from pathlib import Path

import httpx

from capture_suite import Evidence, write_json


SOURCE = Path(__file__).resolve().parents[3] / "tests" / "integration" / "test_experiments.py"
SPEC = importlib.util.spec_from_file_location("test_experiments", SOURCE)
experiments = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(experiments)
Evidence.instrument(experiments)

PROBES = (
    ("p01-v9-order-restart", "V9", "order.payment.response", "crash", 10000,
     "CONFIRMED", (), "order"),
    ("p02-v3-explicit-duplicate", "V3", "order.payment.send", "duplicate", 10000,
     "CONFIRMED", ("INV-03",), None),
    ("p03-v6-reserve-timeout", "V6", "inventory.reserve.commit", "drop_response", 10000,
     "CANCELLED", ("INV-05",), None),
    ("p04-v3-retry-rejected", "V3", "payment.charge.commit", "drop_response", 1000,
     "CANCELLED", ("INV-05",), None),
    ("p05-create-client-retry", "V8", "order.create.commit.after_commit", "crash", 10000,
     "CONFIRMED", (), "order"),
    ("p06-v8-request-loss", "V8", "order.inventory.send", "drop_request", 10000,
     "CONFIRMED", (), None),
    ("p07-v8-atomic-rollback", "V8", "outbox.intent.persist", "crash", 10000,
     None, (), "order"),
)


def run(directory, probe):
    name, variant, action, fault, balance, status, violations, restart = probe
    bench = experiments.Bench(directory, "01-happy")
    directory.mkdir()
    bench.scenario_path = directory / f"{name}.json"
    bench.scenario = {"scenario": name, "variant": variant,
                      "faults": [{"action": action, "type": fault, "occurrence": 1}]}
    bench.audit["scenario"] = bench.scenario
    write_json(bench.scenario_path, bench.scenario)
    with bench:
        bench.request("POST", "inventory", "/lab/stock", json={"sku": "book", "available": 10})
        bench.request("POST", "payment", "/lab/accounts", json={"account_id": "alice", "balance": balance})
        data = {"sku": "book", "quantity": 2, "account_id": "alice", "amount": 1000}
        headers = {"X-Request-ID": "audit-create"}
        loses_creation = name in {"p05-create-client-retry", "p07-v8-atomic-rollback"}
        try:
            bench.request("POST", "order", "/orders", json=data, headers=headers)
        except (httpx.RemoteProtocolError, httpx.ReadError):
            assert loses_creation
        else:
            assert not loses_creation
        if restart:
            assert bench.processes[restart].wait(timeout=10) == 87
            bench.start(restart)
            bench.ready(restart)
        count = 0 if status is None else 1
        if name == "p05-create-client-retry":
            bench.audit["before_client_retry"] = {
                key: bench.audit[key] for key in ("initial_http", "creation")
            }
            bench.request("POST", "order", "/orders", json=data, headers=headers)
            count = 2

        def terminal():
            orders = bench.request("GET", "order", "/state").json()["orders"]
            return len(orders) == count and all(row["status"] == status for row in orders)

        experiments.eventually(terminal)
        state = experiments.capture(bench.client, bench.urls)
        assert tuple(row["invariant"] for row in bench.audit["violations"]) == violations
        if name == "p01-v9-order-restart":
            assert "outbox" not in state["order"]
            assert len(bench.records("payment", "payment.charge.receive")) == 1
        if name == "p05-create-client-retry":
            assert len({row["saga_id"] for row in state["order"]["orders"]}) == 2
            assert len(state["payment"]["charges"]) == 2
        if name == "p06-v8-request-loss":
            assert len(bench.records("inventory", "inventory.reserve.receive")) == 1
            assert len(bench.records("order", "order.retry")) == 1
        if name == "p07-v8-atomic-rollback":
            assert state["order"] == {"orders": [], "outbox": []}
            assert bench.records("inventory", "inventory.reserve.receive") == []
        records = bench.records("order" if action.startswith("outbox") else action.split(".")[0],
                                action, "fault_triggered")
        assert len(records) == 1
        print(f'{name} PASS orders={count} status={status} violations={violations}')


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="saga-probes-") as work:
        for probe in PROBES:
            run(Path(work) / probe[0], probe)

