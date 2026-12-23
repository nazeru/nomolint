from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from common.config import Settings
from common.contracts import StockSeed
from common.receiver import add_remote_routes
from common.runtime import Trial
from services.inventory.repository import Inventory


def create_app() -> FastAPI:
    trial = Trial(Settings("inventory"))
    repository = Inventory(trial)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        repository.initialize()
        trial.start()
        yield

    app = FastAPI(title="Saga bench · Inventory", lifespan=lifespan)
    add_remote_routes(app, trial, repository)

    @app.get("/health")
    async def health():
        return {"service": "inventory", "variant": trial.settings.scenario.variant}

    @app.get("/state")
    async def state():
        return repository.snapshot()

    @app.get("/reservations/{order_id}")
    async def reservations(order_id: str):
        return repository.reservations(order_id)

    if trial.settings.experimental:
        @app.post("/lab/stock", status_code=201)
        async def seed(stock: StockSeed):
            repository.seed(stock)
            return Response(status_code=201)

    return app
