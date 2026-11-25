from uuid import UUID

from fastapi import FastAPI
from sqlalchemy import text

from relay.db import database, ready
from relay.recovery import admin_router
from relay.telemetry import configure


def app():
    engine = database("notifications")
    api = FastAPI(title="ClaimRelay Notifications")

    api.include_router(admin_router(engine, "notifications"))

    @api.get("/health")
    async def health():
        return await ready(engine)

    @api.get("/notifications/{claim_id}")
    async def notices(claim_id: UUID):
        async with engine.connect() as conn:
            rows = await conn.execute(text("""
                SELECT claim_id, outcome, created_at FROM notifications WHERE claim_id=:id
                ORDER BY created_at
            """), {"id": claim_id})
            return [dict(row) for row in rows.mappings()]

    return configure("notifications", "api", api)
