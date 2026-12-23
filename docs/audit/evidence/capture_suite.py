"""Run the existing suite and retain live HTTP observations and process logs."""

import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

import pytest

from observer.invariants import evaluate


EVIDENCE = Path(__file__).resolve().parent
SERVICES = ("order", "inventory", "payment")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sql_state(directory):
    result = {}
    for service in SERVICES:
        for name in (service, "fault-control"):
            database = directory / service / f"{name}.sqlite3"
            if not database.is_file():
                continue
            with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
                connection.row_factory = sqlite3.Row
                result[f"{service}/{name}"] = {
                    table: [dict(row) for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid')]
                    for table, in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                    ).fetchall()
                }
    return result


class Evidence:
    def pytest_collection_modifyitems(self, items):
        modules = {item.module for item in items if item.module.__name__ == "test_experiments"}
        for module in modules:
            self.instrument(module)

    @staticmethod
    def instrument(module):
        base = module.Bench
        capture = module.capture

        def record_capture(client, urls):
            state = capture(client, urls)
            client.audit["final_http"] = state
            client.audit["violations"] = [asdict(item) for item in evaluate(**state)]
            return state

        class RecordedBench(base):
            def __init__(self, directory, scenario):
                super().__init__(directory, scenario)
                self.audit = {"scenario": self.scenario, "restarts": []}
                self.client.audit = self.audit

            def request(self, method, service, path, **kwargs):
                if (method, service, path) != ("POST", "order", "/orders"):
                    return super().request(method, service, path, **kwargs)
                self.audit["initial_http"] = capture(self.client, self.urls)
                self.audit["order_request"] = kwargs["json"]
                try:
                    response = super().request(method, service, path, **kwargs)
                except Exception as error:
                    self.audit["creation"] = {"error": type(error).__name__}
                    raise
                self.audit["creation"] = {"status_code": response.status_code, "body": response.json()}
                return response

            def start(self, service):
                if service in self.processes:
                    previous = self.processes[service]
                    self.audit["restarts"].append({"service": service, "exit_code": previous.poll(),
                                                   "previous_pid": previous.pid})
                super().start(service)
                if self.audit["restarts"] and self.audit["restarts"][-1]["service"] == service:
                    self.audit["restarts"][-1]["new_pid"] = self.processes[service].pid

            def close(self):
                super().close()
                target = EVIDENCE / "scenarios" / self.scenario_path.stem
                target.mkdir(parents=True, exist_ok=True)
                write_json(target / "observations.json", self.audit)
                write_json(target / "sqlite.json", sql_state(self.directory))
                for service in SERVICES:
                    source = self.log_path(service)
                    if source.exists():
                        shutil.copyfile(source, target / source.name)

        module.capture = record_capture
        module.Bench = RecordedBench


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="saga-audit-") as directory:
        raise SystemExit(pytest.main(
            ["-vv", "-p", "no:cacheprovider", f"--basetemp={directory}"], plugins=[Evidence()]
        ))

