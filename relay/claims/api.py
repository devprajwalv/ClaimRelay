import json
import os
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, HTTPException, Request as HttpRequest, Response
from fastapi.routing import APIRoute
from opentelemetry import trace
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import text

from relay.db import database, ready
from relay.recovery import admin_router
from relay.telemetry import configure, event_span
from relay.events import PaymentIntent, Reserve, Request
from relay.outbox import emit
from relay.money import Rupees


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_rupees: Rupees
    simulate_decline: StrictBool = False
    payment_intent: PaymentIntent | None = None


class ClaimView(BaseModel):
    id: UUID
    amount_rupees: Decimal
    currency: Literal["INR"] = "INR"
    state: str
    failure_reason: str | None


class ExactAmountRequest(HttpRequest):
    async def json(self):
        # Preserve fractional JSON tokens until Pydantic validates the decimal scale.
        return json.loads(await self.body(), parse_float=str, parse_constant=str)


class SubmissionRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handle_submission(request: HttpRequest):
            return await handle(ExactAmountRequest(request.scope, request.receive))

        return handle_submission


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

    submissions = APIRouter(route_class=SubmissionRoute)

    @submissions.post("/claims", response_model=ClaimView, status_code=201)
    async def submit(body: Submission):
        if body.payment_intent and body.simulate_decline:
            raise HTTPException(422, "Choose a Stripe test payment or a simulated decline")
        if body.payment_intent and os.getenv("STRIPE_SANDBOX_ENABLED") != "1":
            raise HTTPException(503, "Stripe sandbox is disabled")
        async with engine.begin() as conn:
            result = await conn.execute(text("""
                INSERT INTO claims (id, amount_rupees, simulate_decline, payment_intent)
                VALUES (:id, :amount_rupees, :simulate_decline, :payment_intent)
                ON CONFLICT (payment_intent) DO NOTHING RETURNING *
            """), {"id": uuid4(), **body.model_dump()})
            row = result.mappings().one_or_none()
            if row is None:
                raise HTTPException(409, "This test payment already has a claim")
            return row

    app.include_router(submissions)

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
                                    payload=Request(amount_rupees=row["amount_rupees"],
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
