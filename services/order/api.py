import asyncio
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response

from common.config import Settings
from common.contracts import Context, OrderRequest
from common.runtime import Trial
from common.transport import Transport
from services.order.recovery import direct, recover
from services.order.repository import Orders
from services.order.saga import Saga


def create_app() -> FastAPI:
    trial = Trial(Settings("order"))
    repository = Orders(trial)
    saga = worker = None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal saga, worker
        repository.initialize()
        trial.start()
        async with httpx.AsyncClient(timeout=trial.settings.timeout, trust_env=False) as client:
            saga = Saga(trial, repository, Transport(trial, client))
            if repository.policy.recovery != "direct":
                worker = asyncio.create_task(recover(repository, saga))
            try:
                yield
            finally:
                if worker:
                    worker.cancel()
                    with suppress(asyncio.CancelledError):
                        await worker

    app = FastAPI(title="Saga bench · Order", lifespan=lifespan)

    @app.get("/health")
    async def health():
        if worker and worker.done():
            raise HTTPException(503, "recovery worker stopped")
        return {"service": "order", "variant": trial.settings.scenario.variant}

    @app.post("/orders", status_code=202)
    async def create(data: OrderRequest, request: Request, response: Response, background: BackgroundTasks):
        if data.reject_confirmation and not trial.settings.experimental:
            raise HTTPException(422, "reject_confirmation requires experimental mode")
        saga_id, order_id = str(uuid4()), str(uuid4())
        context = Context(saga_id, order_id, f"{saga_id}:create", str(uuid4()),
                          request.headers.get("X-Request-ID") or str(uuid4()))
        trial.log("order.create.receive", "request_received", context)
        trial.point("order.create.receive", context)
        order = repository.create(data, context)
        if repository.policy.recovery == "direct":
            background.add_task(direct, saga, order)
        state = repository.get(order_id)
        context = context.updated(response_id=str(uuid4()))
        response.headers["X-Request-ID"] = context.request_id
        response.headers["X-Response-ID"] = context.response_id
        trial.log("order.create.response", "response_sending", context, status=202)
        trial.point("order.create.response", context)
        return state

    @app.get("/orders/{order_id}")
    async def get(order_id: str):
        order = repository.get(order_id)
        if order is None:
            raise HTTPException(404, "order not found")
        return order

    @app.get("/state")
    async def state():
        return repository.snapshot()

    return app
