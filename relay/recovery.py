"""Persist dead letters and audit replay through the receiving service."""
import hashlib
import json
import os
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import APIKeyHeader
from sqlalchemy import text

from relay.broker import channel, publish
from relay.events import routes, wire

api_key = APIKeyHeader(name="X-Admin-Token", auto_error=False)


def authorize(token: str | None = Depends(api_key)):
    expected = os.environ["ADMIN_TOKEN"]
    if not expected or not token or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Admin token required")


async def archive(engine, msg):
    # A stable failure key also deduplicates a dead letter delivered after an archive crash.
    digest = hashlib.sha256(msg.body).digest()
    failure_id = UUID(bytes=digest[:16])
    headers = msg.headers
    async with engine.begin() as conn:
        await conn.execute(text("""
            INSERT INTO failed_messages (id, body, diagnostic, attempts, trace_headers)
            VALUES (:id, :body, :diagnostic, :attempts, CAST(:headers AS jsonb))
            ON CONFLICT (id) DO UPDATE SET diagnostic=excluded.diagnostic,
                attempts=excluded.attempts, last_failed_at=now()
        """), {"id": failure_id, "body": msg.body, "diagnostic": headers["diagnostic"],
               "attempts": headers["attempt"], "headers": json.dumps({
                   k: headers[k] for k in ("traceparent", "tracestate") if k in headers})})
    await msg.ack()


def admin_router(engine, service, prefix="", connect=channel):
    router = APIRouter(prefix="/admin", tags=["recovery"], dependencies=[Depends(authorize)])

    @router.get("/failures")
    async def failures():
        async with engine.connect() as conn:
            rows = await conn.execute(text("""
                SELECT f.id, f.diagnostic, f.attempts, f.last_failed_at, count(r.id) AS replay_attempts
                FROM failed_messages f LEFT JOIN replay_attempts r ON r.failure_id=f.id
                GROUP BY f.id ORDER BY f.last_failed_at DESC LIMIT 100
            """))
            return [dict(row) for row in rows.mappings()]

    @router.get("/failures/{failure_id}")
    async def inspect(failure_id: UUID):
        async with engine.connect() as conn:
            row = (await conn.execute(text("SELECT * FROM failed_messages WHERE id=:id"),
                                      {"id": failure_id})).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Failure not found")
            runs = await conn.execute(text("""
                SELECT id, status, created_at FROM replay_attempts WHERE failure_id=:id ORDER BY created_at
            """), {"id": failure_id})
            return {**row, "body": row["body"].decode(errors="replace"), "replays": runs.mappings().all()}

    @router.post("/failures/{failure_id}/replay", status_code=202)
    async def replay(failure_id: UUID):
        attempt = uuid4()
        async with engine.begin() as conn:
            row = (await conn.execute(text("SELECT body, trace_headers FROM failed_messages WHERE id=:id"),
                                      {"id": failure_id})).one_or_none()
            if row is None:
                raise HTTPException(404, "Failure not found")
            try:
                event = wire.validate_json(row.body)
                if routes[event.event_type] != service:
                    raise ValueError("Wrong consumer")
            except ValueError:
                raise HTTPException(422, "The archived envelope is invalid for this consumer") from None
            await conn.execute(text("""
                INSERT INTO replay_attempts (id, failure_id) VALUES (:attempt, :id)
            """), {"attempt": attempt, "id": failure_id})
        status = "confirmed"
        try:
            async with connect() as ch:
                await publish(ch, prefix + service, row.body, row.trace_headers)
        except Exception:
            status = "unconfirmed"
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE replay_attempts SET status=:status WHERE id=:id"),
                               {"status": status, "id": attempt})
        if status == "unconfirmed":
            raise HTTPException(503, "Replay unconfirmed. The original failure is available for retry.")
        return {"attempt_id": attempt, "event_id": event.event_id, "correlation_id": event.correlation_id}

    return router
