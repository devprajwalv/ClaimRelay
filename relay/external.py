"""Durable delivery of provider requests. One worker owns a locked job per attempt."""
import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib import import_module

import httpx
from fastapi import APIRouter, Depends, HTTPException
from opentelemetry.trace import SpanKind
from pydantic import ValidationError
from sqlalchemy import text

from relay.events import RefundRequested, Terminal, wire
from relay.recovery import authorize
from relay.telemetry import carrier, event_span


@dataclass
class Delivery:
    provider_id: str | None = None
    retry_after: int | None = None


class NeedsReview(Exception):
    """An operator must reconcile this request before retrying it."""


def within_retry_window(job):
    # Leave headroom before a provider can expire its 24-hour idempotency key.
    return datetime.now(UTC) - job["created_at"] < timedelta(hours=23)


async def enqueue(conn, key, event, config):
    await conn.execute(text("""
        INSERT INTO external_jobs(job_key,event,config,trace_headers)
        VALUES (:key,CAST(:event AS jsonb),CAST(:config AS jsonb),CAST(:trace AS jsonb))
        ON CONFLICT DO NOTHING
    """), {"key": key, "event": event.model_dump_json(), "config": json.dumps(config),
           "trace": json.dumps(carrier())})


async def deliver_one(engine, service, client):
    deliver = import_module(f"relay.{service}.provider").deliver
    async with engine.begin() as conn:
        job = (await conn.execute(text("""
            SELECT * FROM external_jobs WHERE status='pending' AND next_at <= now()
            ORDER BY next_at,job_key LIMIT 1 FOR UPDATE SKIP LOCKED
        """))).mappings().one_or_none()
        if job is None:
            return False
        errors, diagnostic, delay = 0, None, 30
        provider_id = job["provider_id"]
        try:
            event = wire.validate_python(job["event"])
            expected = {"refunds": RefundRequested, "notifications": Terminal}[service]
            if not isinstance(event, expected):
                raise NeedsReview("Stored event does not belong to this provider")
            if not isinstance(job["config"], dict) or not isinstance(job["trace_headers"], dict):
                raise NeedsReview("Invalid stored provider job metadata")
            with event_span("deliver " + event.event_type, service, event, SpanKind.CLIENT, job["trace_headers"]):
                result = await deliver(conn, client, job, event)
            provider_id = result.provider_id
            status = "done"
            if result.retry_after is not None:
                status, delay = "pending", result.retry_after
        except ValidationError:
            status, diagnostic = "review", "Invalid stored provider event"
        except NeedsReview as exc:
            status, diagnostic = "review", str(exc)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            errors = job["errors"] + 1
            status = "review" if errors >= 6 else "pending"
            delay = min(300, 2 ** errors)
            # Avoid persisting provider response bodies or request credentials.
            diagnostic = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                diagnostic += f" HTTP {exc.response.status_code}"
        await conn.execute(text("""
            UPDATE external_jobs SET status=:status, provider_id=:provider_id, errors=:errors,
                diagnostic=:diagnostic, next_at=now() + make_interval(secs => :delay)
            WHERE job_key=:key
        """), {"key": job["job_key"], "status": status, "provider_id": provider_id,
               "errors": errors, "diagnostic": diagnostic, "delay": delay})
        return True


async def run_deliveries(engine, service):
    async with httpx.AsyncClient(timeout=8) as client:
        while True:
            if not await deliver_one(engine, service, client):
                await asyncio.sleep(1)


def job_router(engine):
    router = APIRouter(prefix="/admin/provider-jobs", dependencies=[Depends(authorize)], tags=["recovery"])

    @router.get("")
    async def inspect():
        async with engine.connect() as conn:
            rows = await conn.execute(text("""
                SELECT job_key,status,provider_id,errors,diagnostic,next_at FROM external_jobs
                WHERE status <> 'done' ORDER BY created_at LIMIT 100
            """))
            return [dict(row) for row in rows.mappings()]

    @router.post("/{key}/retry", status_code=202)
    async def retry(key: str):
        async with engine.begin() as conn:
            updated = await conn.scalar(text("""
                UPDATE external_jobs SET status='pending',errors=0,next_at=now()
                WHERE job_key=:key AND status='review' RETURNING job_key
            """), {"key": key})
            if updated is None:
                raise HTTPException(409, "Job is not awaiting review")
        return {"job_key": updated}
    return router
