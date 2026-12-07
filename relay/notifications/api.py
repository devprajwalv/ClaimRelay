from uuid import UUID

from fastapi import FastAPI
from sqlalchemy import text

from relay.db import database, ready
from relay.external import job_router
from relay.recovery import admin_router
from relay.telemetry import configure


def app():
    engine = database("notifications")
    api = FastAPI(title="ClaimRelay Notifications")

    api.include_router(admin_router(engine, "notifications"))
    api.include_router(job_router(engine))

    @api.get("/health")
    async def health():
        return await ready(engine)

    @api.get("/notifications/{claim_id}")
    async def notices(claim_id: UUID):
        async with engine.connect() as conn:
            rows = await conn.execute(text("""
                SELECT n.claim_id,n.outcome,n.created_at,
                    COALESCE(j.status,'recorded') AS email_delivery, j.provider_id AS email_id
                FROM notifications n LEFT JOIN external_jobs j
                    ON j.job_key=concat('notice-',n.claim_id,'-',n.outcome)
                WHERE n.claim_id=:id ORDER BY n.created_at
            """), {"id": claim_id})
            return [dict(row) for row in rows.mappings()]

    return configure("notifications", "api", api)
