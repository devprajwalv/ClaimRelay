from uuid import UUID

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from relay.db import database, ready
from relay.external import job_router
from relay.recovery import admin_router
from relay.telemetry import configure


def create_app(engine):
    app = FastAPI(title="ClaimRelay Refunds")

    app.include_router(admin_router(engine, "refunds"))
    app.include_router(job_router(engine))

    @app.get("/health")
    async def health():
        return await ready(engine)

    @app.get("/refunds/{claim_id}")
    async def lookup(claim_id: UUID):
        async with engine.connect() as conn:
            row = (await conn.execute(text("""
                SELECT claim_id, amount_rupees::text AS amount_rupees, 'INR' AS currency, outcome, created_at, provider_refund_id
                FROM refunds WHERE claim_id=:id
            """), {"id": claim_id})).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Refund not found")
            return dict(row)

    return app


def app():
    return configure("refunds", "api", create_app(database("refunds")))
