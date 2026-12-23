from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

PositiveInt = Annotated[int, Field(strict=True, ge=1, le=1_000_000_000)]
Balance = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]
Key = Annotated[str, Field(min_length=1, max_length=120)]


class Step(StrEnum):
    RESERVE = "reserve"
    CHARGE = "charge"
    CONFIRM = "confirm"
    REFUND = "refund"
    RELEASE = "release"
    CANCEL = "cancel"
    DONE = "done"


REMOTE = {
    Step.RESERVE: "inventory",
    Step.CHARGE: "payment",
    Step.REFUND: "payment",
    Step.RELEASE: "inventory",
}


def operation_id(saga_id: str, step: Step) -> str:
    return f"{saga_id}:{step}"


@dataclass(frozen=True)
class Context:
    saga_id: str | None = None
    order_id: str | None = None
    operation_id: str | None = None
    attempt_id: str | None = None
    request_id: str | None = None
    response_id: str | None = None

    def updated(self, **identifiers):
        return replace(self, **identifiers)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderRequest(StrictModel):
    sku: Key
    quantity: PositiveInt
    account_id: Key
    amount: PositiveInt
    reject_confirmation: bool = False


class Command(OrderRequest):
    saga_id: Key
    order_id: Key
    operation_id: Key
    attempt_id: Key

    def context(self, request_id: str | None) -> Context:
        return Context(self.saga_id, self.order_id, self.operation_id, self.attempt_id, request_id)


class Outcome(StrictModel):
    operation_id: Key
    accepted: bool
    reason: str | None = None


class StockSeed(StrictModel):
    sku: Key
    available: Balance


class AccountSeed(StrictModel):
    account_id: Key
    balance: Balance
