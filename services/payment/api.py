from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from common.config import Settings
from common.contracts import AccountSeed
from common.receiver import add_remote_routes
from common.runtime import Trial
from services.payment.repository import Payment


def create_app() -> FastAPI:
    trial = Trial(Settings("payment"))
    repository = Payment(trial)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        repository.initialize()
        trial.start()
        yield

    app = FastAPI(title="Saga bench · Payment", lifespan=lifespan)
    add_remote_routes(app, trial, repository)

    @app.get("/health")
    async def health():
        return {"service": "payment", "variant": trial.settings.scenario.variant}

    @app.get("/state")
    async def state():
        return repository.snapshot()

    @app.get("/payments/{order_id}")
    async def payments(order_id: str):
        return repository.snapshot(order_id)

    if trial.settings.experimental:
        @app.post("/lab/accounts", status_code=201)
        async def seed(account: AccountSeed):
            repository.seed(account)
            return Response(status_code=201)

    return app
