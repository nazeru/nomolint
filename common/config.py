import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from variants import VARIANTS, Policy


class Fault(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str
    occurrence: int = Field(ge=1)
    type: Literal["drop_request", "drop_response", "crash", "duplicate", "delay_response"]
    delay_seconds: float | None = Field(default=None, gt=0, le=60)

    @model_validator(mode="after")
    def validate_point(self):
        if self.type in {"drop_request", "duplicate"} and self.action not in {
            "order.inventory.send", "order.payment.send"
        }:
            raise ValueError("request faults require an order transport send action")
        if self.type in {"drop_response", "delay_response"} and self.action not in {
            f"{service}.{operation}.{point}"
            for service, operations in (
                ("inventory", ("reserve", "release")), ("payment", ("charge", "refund"))
            )
            for operation in operations
            for point in ("commit", "before_response")
        }:
            raise ValueError("response faults require a remote command commit or before_response")
        if self.type == "delay_response" and self.delay_seconds is None:
            raise ValueError("delay_response requires delay_seconds")
        return self


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: str
    variant: str
    faults: list[Fault] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_plan(self):
        if self.variant not in VARIANTS:
            raise ValueError(f"unknown variant: {self.variant}")
        points = [(fault.action, fault.occurrence) for fault in self.faults]
        if len(set(points)) != len(points):
            raise ValueError("only one fault can be selected for each action occurrence")
        return self


class Settings:
    def __init__(self, service: str):
        self.service = service
        self.directory = Path(os.getenv("BENCH_DATA_DIR", f".bench/{service}"))
        self.directory.mkdir(parents=True, exist_ok=True)
        self.experimental = os.getenv("BENCH_EXPERIMENTAL", "0") == "1"
        scenario_path = os.getenv("BENCH_SCENARIO")
        if scenario_path and not self.experimental:
            raise ValueError("BENCH_SCENARIO requires BENCH_EXPERIMENTAL=1")
        self.scenario = (
            Scenario.model_validate_json(Path(scenario_path).read_text(encoding="utf-8"))
            if scenario_path else Scenario(scenario="default", variant=os.getenv("BENCH_VARIANT", "V8"))
        )
        self.policy: Policy = VARIANTS[self.scenario.variant]
        self.timeout = float(os.getenv("BENCH_HTTP_TIMEOUT", "0.5"))
        self.poll_interval = float(os.getenv("BENCH_POLL_INTERVAL", "0.1"))
        if not (self.timeout > 0 and self.poll_interval > 0):
            raise ValueError("timeout and poll interval must be positive")
        self.urls = {
            "inventory": os.getenv("INVENTORY_URL", "http://127.0.0.1:8001"),
            "payment": os.getenv("PAYMENT_URL", "http://127.0.0.1:8002"),
        }
