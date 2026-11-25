from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response
from opentelemetry import trace
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import text

from relay.db import database, ready
from relay.recovery import admin_router
from relay.telemetry import configure, event_span
from relay.events import Reserve, Request
from relay.outbox import emit


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
    simulate_decline: StrictBool = False


class ClaimView(BaseModel):
    id: UUID
    amount_paise: int
    currency: Literal["INR"] = "INR"
    state: str
    failure_reason: str | None


def create_app(engine):
    @asynccontextmanager
    async def lifespan(app):
        yield
        await engine.dispose()

    app = FastAPI(title="ClaimRelay Claims", lifespan=lifespan)

    app.include_router(admin_router(engine, "claims"))

    @app.get("/health")
    async def health():
        return await ready(engine)

    @app.post("/claims", response_model=ClaimView, status_code=201)
    async def submit(body: Submission):
        async with engine.begin() as conn:
            result = await conn.execute(text("""
                INSERT INTO claims (id, amount_paise, simulate_decline)
                VALUES (:id, :amount_paise, :simulate_decline) RETURNING *
            """), {"id": uuid4(), **body.model_dump()})
            return result.mappings().one()

    @app.get("/claims/{claim_id}", response_model=ClaimView)
    async def lookup(claim_id: UUID):
        async with engine.connect() as conn:
            row = (await conn.execute(text("SELECT * FROM claims WHERE id=:id"),
                                      {"id": claim_id})).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Claim not found")
            return row

    @app.post("/claims/{claim_id}/approve", response_model=ClaimView, status_code=202)
    async def approve(claim_id: UUID, response: Response):
        async with engine.begin() as conn:
            row = (await conn.execute(text("SELECT * FROM claims WHERE id=:id FOR UPDATE"),
                                      {"id": claim_id})).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Claim not found")
            if row["state"] != "submitted":
                return row
            event = Reserve(claim_id=claim_id, correlation_id=claim_id,
                                    payload=Request(amount_paise=row["amount_paise"],
                                                    simulate_decline=row["simulate_decline"]))
            with event_span("approve claim", "claims", event, SpanKind.INTERNAL):
                trace_id = trace.get_current_span().get_span_context().trace_id
                if trace_id:
                    response.headers["X-Trace-ID"] = format(trace_id, "032x")
                await emit(conn, event)
            return (await conn.execute(text("""
                UPDATE claims SET state='budget_pending', saga_version=2 WHERE id=:id RETURNING *
            """), {"id": claim_id})).mappings().one()

    return app


def app():
    return configure("claims", "api", create_app(database("claims")))
