from fastapi import FastAPI
from sqlalchemy import text

from relay.db import database, ready
from relay.recovery import admin_router
from relay.telemetry import configure


def app():
    engine = database("budget")
    api = FastAPI(title="ClaimRelay Refund Budget")

    api.include_router(admin_router(engine, "budget"))

    @api.get("/health")
    async def health():
        return await ready(engine)

    @api.get("/budget")
    async def balance():
        async with engine.connect() as conn:
            return {"available_paise": await conn.scalar(text("SELECT available_paise FROM budget WHERE id=1")),
                    "currency": "INR"}

    return configure("budget", "api", api)
