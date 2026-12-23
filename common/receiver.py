import asyncio
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from starlette.responses import JSONResponse, Response

from common.contracts import Command, Context, Outcome, REMOTE, Step, operation_id
from common.runtime import Trial


class NoResponse(Response):
    async def __call__(self, scope, receive, send):
        while (await receive())["type"] != "http.disconnect":
            pass


async def send_outcome(trial: Trial, action: str, outcome: Outcome | None,
                       context: Context, after_commit_fault=None) -> Response:
    context = context.updated(response_id=str(uuid4()))
    fault = trial.point(f"{action}.before_response", context) or after_commit_fault
    if fault and fault.type == "drop_response":
        return NoResponse()
    if fault and fault.type == "delay_response":
        await asyncio.sleep(fault.delay_seconds)
    trial.log(f"{action}.response", "response_sending", context, known=outcome is not None)
    trial.point(f"{action}.response", context)
    headers = {"X-Response-ID": context.response_id}
    if context.request_id is not None:
        headers["X-Request-ID"] = context.request_id
    return JSONResponse(outcome.model_dump() if outcome else None, headers=headers)


def add_remote_routes(app: FastAPI, trial: Trial, repository) -> None:
    service = trial.settings.service

    @app.post("/commands/{step}", response_model=Outcome)
    async def command(step: Step, message: Command, request: Request):
        if REMOTE.get(step) != service:
            raise HTTPException(404, "unknown command")
        if message.operation_id != operation_id(message.saga_id, step):
            raise HTTPException(422, "operation_id does not match the logical command")
        context = message.context(request.headers.get("X-Request-ID"))
        action = f"{service}.{step}"
        trial.log(f"{action}.receive", "request_received", context)
        trial.point(f"{action}.receive", context)
        outcome, committed = repository.apply(step, message, context)
        fault = trial.point(f"{action}.commit", context) if committed else None
        return await send_outcome(trial, action, outcome, context, fault)

    @app.get("/operations/{identifier}", response_model=Outcome | None)
    async def operation(identifier: str, request: Request):
        context = Context(
            saga_id=request.headers.get("X-Saga-ID"),
            order_id=request.headers.get("X-Order-ID"),
            operation_id=identifier,
            attempt_id=request.headers.get("X-Attempt-ID"),
            request_id=request.headers.get("X-Request-ID"),
        )
        action = f"{service}.operation"
        trial.log(f"{action}.receive", "request_received", context)
        trial.point(f"{action}.receive", context)
        outcome = repository.receipt(identifier, context)
        return await send_outcome(trial, action, outcome, context)
