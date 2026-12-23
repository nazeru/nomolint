from dataclasses import dataclass
from uuid import uuid4

import httpx

from common.contracts import Command, Context, Outcome, Step
from common.runtime import Trial


@dataclass(frozen=True)
class Exchange:
    context: Context
    outcome: Outcome | None = None
    failure: str | None = None


def new_attempt(context: Context) -> Context:
    return context.updated(attempt_id=str(uuid4()), request_id=str(uuid4()), response_id=None)


class Transport:
    def __init__(self, trial: Trial, client: httpx.AsyncClient):
        self.trial = trial
        self.client = client

    async def command(self, service: str, step: Step, order: dict, context: Context) -> Exchange:
        action = f"order.{service}"
        url = f"{self.trial.settings.urls[service]}/commands/{step}"
        result, duplicate = await self.send_command(action, url, order, context)
        while duplicate:
            context = new_attempt(context)
            self.trial.log(f"{action}.duplicate", "duplicate_attempt", context, step=step)
            extra, duplicate = await self.send_command(action, url, order, context)
            if result.outcome is None:
                result = extra
        return result

    async def send_command(self, action: str, url: str, order: dict,
                           context: Context) -> tuple[Exchange, bool]:
        command = Command(
            **{key: order[key] for key in ("sku", "quantity", "account_id", "amount", "reject_confirmation")},
            saga_id=context.saga_id, order_id=context.order_id,
            operation_id=context.operation_id, attempt_id=context.attempt_id,
        )
        fault = self.trial.point(f"{action}.send", context)
        if fault and fault.type == "drop_request":
            result = self.failed(action, context, "timeout", "injected_request_loss")
            return result, False
        result = await self.exchange(action, "POST", url, context, command)
        return result, bool(fault and fault.type == "duplicate")

    async def lookup(self, service: str, context: Context) -> Exchange:
        action = "order.reconcile"
        url = str(httpx.URL(self.trial.settings.urls[service]).copy_with(
            path=f"/operations/{context.operation_id}"
        ))
        self.trial.point(f"{action}.send", context)
        return await self.exchange(action, "GET", url, context)

    async def exchange(self, action: str, method: str, url: str, context: Context,
                       command: Command | None = None) -> Exchange:
        headers = {
            "X-Saga-ID": context.saga_id, "X-Order-ID": context.order_id,
            "X-Attempt-ID": context.attempt_id, "X-Request-ID": context.request_id,
        }
        kwargs = {"json": command.model_dump()} if command else {}
        self.trial.log(f"{action}.send", "request_sending", context, method=method, url=url)
        try:
            response = await self.client.request(method, url, headers=headers, **kwargs)
        except httpx.TimeoutException as error:
            return self.failed(action, context, "timeout", type(error).__name__)
        except httpx.RequestError as error:
            return self.failed(action, context, "unavailable", type(error).__name__)
        context = context.updated(response_id=response.headers.get("X-Response-ID"))
        self.trial.log(f"{action}.response", "response_received", context, status=response.status_code)
        self.trial.point(f"{action}.response", context)
        try:
            response.raise_for_status()
            if response.headers.get("X-Request-ID") != context.request_id or not context.response_id:
                raise ValueError("response correlation identifiers are missing or wrong")
            body = response.json()
            outcome = None if method == "GET" and body is None else Outcome.model_validate(body)
            if outcome is not None and outcome.operation_id != context.operation_id:
                raise ValueError("unexpected operation id in response")
        except (httpx.HTTPStatusError, ValueError) as error:
            return self.failed(action, context, "invalid_response", type(error).__name__)
        return Exchange(context, outcome)

    def failed(self, action: str, context: Context, failure: str, detail: str) -> Exchange:
        self.trial.log(f"{action}.{failure}", "result_unknown", context, detail=detail)
        self.trial.point(f"{action}.{failure}", context)
        return Exchange(context, failure=failure)
