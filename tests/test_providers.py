"""Real inbox/outbox transactions and simulated provider HTTP responses."""
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from relay.events import RefundRequested, Request, Terminal, TerminalOutcome
from relay.external import deliver_one, job_router
from relay.worker import process


def request(intent="pi_demo"):
    return RefundRequested(claim_id=uuid4(), correlation_id=uuid4(),
                           payload=Request(amount_rupees='12.50', simulate_decline=False, payment_intent=intent))


async def due(engine):
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE external_jobs SET next_at=now()"))


async def test_stripe_sandbox_submission_gate(client, monkeypatch):
    body = {"amount_rupees": "12.50", "payment_intent": "pi_demo"}
    monkeypatch.delenv("STRIPE_SANDBOX_ENABLED", raising=False)
    assert (await client.post("/claims", json=body)).status_code == 503
    monkeypatch.setenv("STRIPE_SANDBOX_ENABLED", "1")
    assert (await client.post("/claims", json={**body, "simulate_decline": True})).status_code == 422
    assert (await client.post("/claims", json=body)).status_code == 201
    assert (await client.post("/claims", json=body)).status_code == 409


@pytest.mark.parametrize("terminal", ["succeeded", "failed"])
async def test_stripe_uncertain_create_reconciled_then_polled(databases, monkeypatch, terminal):
    engine = await databases("refunds")
    event = request()
    await process(engine, "refunds", event)
    await process(engine, "refunds", event.model_copy(update={"event_id": uuid4()}))
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_test_fixture")
    posts = []
    refund = {"id": "re_demo", "payment_intent": "pi_demo", "amount": 1250, "currency": "inr",
              "metadata": {"claim_id": str(event.claim_id)}, "status": "pending"}

    def provider(req):
        path = req.url.path
        if path.endswith("/payment_intents/pi_demo"):
            return httpx.Response(200, json={"livemode": False, "status": "succeeded",
                                             "currency": "inr", "amount_received": 1250})
        if req.method == "POST":
            posts.append(req.headers["Idempotency-Key"])
            raise httpx.ReadTimeout("Lost reply after provider accepted the refund")
        if path.endswith("/refunds/re_demo"):
            return httpx.Response(200, json={**refund, "status": terminal})
        assert req.url.params["payment_intent"] == "pi_demo"
        return httpx.Response(200, json={"has_more": False, "data": [refund] if posts else []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        for _ in range(3):
            await due(engine)
            assert await deliver_one(engine, "refunds", http)
            async with engine.connect() as conn:
                assert await conn.scalar(text("SELECT count(*) FROM outbox")) == 0
        await due(engine)
        assert await deliver_one(engine, "refunds", http)
        assert not await deliver_one(engine, "refunds", http)
    assert posts == [f"refund-{event.claim_id}"]
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT provider_refund_id FROM refunds")) == "re_demo"
        result = await conn.scalar(text("SELECT body FROM outbox"))
        assert result["payload"]["outcome"] == ("declined" if terminal == "failed" else "succeeded")


async def test_uncertain_refund_then_missing_payment_keeps_job_for_review(databases, monkeypatch):
    engine = await databases("refunds")
    await process(engine, "refunds", request())
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_test_fixture")
    submissions = []

    def provider(req):
        if req.method == "POST":
            submissions.append(req.headers["Idempotency-Key"])
            raise httpx.ReadTimeout("Refund accepted but response lost")
        if req.url.path.endswith("/refunds"):
            return httpx.Response(200, json={"has_more": False, "data": []})
        if submissions:
            return httpx.Response(404, json={"error": {"code": "resource_missing"}})
        return httpx.Response(200, json={"livemode": False, "status": "succeeded",
                                         "currency": "inr", "amount_received": 1250})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        assert await deliver_one(engine, "refunds", http)  # commit submission marker
        assert await deliver_one(engine, "refunds", http)  # lose response
        await due(engine)
        assert await deliver_one(engine, "refunds", http)  # reconcile
    assert len(submissions) == 1
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT status FROM external_jobs")) == "review"
        assert await conn.scalar(text("SELECT outcome FROM refunds")) == "pending"
        assert await conn.scalar(text("SELECT count(*) FROM outbox")) == 0


@pytest.mark.parametrize("legacy", [False, True])
async def test_missing_payment_before_submission_and_after_upgrade(databases, monkeypatch, legacy):
    engine = await databases("refunds")
    await process(engine, "refunds", request())
    if legacy:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE external_jobs SET config='{}'"))
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_test_fixture")

    def provider(req):
        assert req.method == "GET"
        if req.url.path.endswith("/refunds"):
            return httpx.Response(200, json={"has_more": False, "data": []})
        return httpx.Response(404, json={"error": {"code": "resource_missing"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        await deliver_one(engine, "refunds", http)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT status FROM external_jobs")) == ("review" if legacy else "done")
        assert await conn.scalar(text("SELECT outcome FROM refunds")) == ("pending" if legacy else "declined")
        assert await conn.scalar(text("SELECT count(*) FROM outbox")) == (0 if legacy else 1)


async def test_invalid_job_does_not_block_next_notification(databases, monkeypatch):
    engine = await databases("notifications")
    monkeypatch.setenv("EMAIL_DELIVERY", "resend")
    monkeypatch.setenv("RESEND_FROM", "demo@example.org")
    monkeypatch.setenv("RESEND_TO", "reviewer@example.org")
    monkeypatch.setenv("RESEND_API_KEY", "fixture")
    async with engine.begin() as conn:
        await conn.execute(text("""
            INSERT INTO external_jobs(job_key,event,config,trace_headers,next_at)
            VALUES ('invalid','{}','{}','{}',now()-interval '1 hour')
        """))
    event = Terminal(claim_id=uuid4(), correlation_id=uuid4(), payload=TerminalOutcome(outcome="refunded"))
    await process(engine, "notifications", event)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"id":"sent"}))) as http:
        assert await deliver_one(engine, "notifications", http)
        assert await deliver_one(engine, "notifications", http)
        assert not await deliver_one(engine, "notifications", http)
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT status, diagnostic FROM external_jobs WHERE job_key='invalid'"))).one() == (
            "review", "Invalid stored provider event")
        assert await conn.scalar(text("SELECT status FROM external_jobs WHERE provider_id='sent'")) == "done"


async def test_live_stripe_key_never_sent(databases, monkeypatch):
    engine = await databases("refunds")
    await process(engine, "refunds", request())
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_live_fixture")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: pytest.fail("Live key used"))) as http:
        await deliver_one(engine, "refunds", http)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT status FROM external_jobs")) == "review"
        assert await conn.scalar(text("SELECT outcome FROM refunds")) == "pending"
        assert await conn.scalar(text("SELECT count(*) FROM outbox")) == 0


@pytest.mark.parametrize("expired", [False, True])
async def test_notification_email_delivery(databases, monkeypatch, expired):
    engine = await databases("notifications")
    for name, value in {"EMAIL_DELIVERY":"resend", "RESEND_FROM":"sender@example.org",
                        "RESEND_TO":"reviewer@example.org", "RESEND_API_KEY":"fixture"}.items():
        monkeypatch.setenv(name, value)
    event = Terminal(claim_id=uuid4(), correlation_id=uuid4(), payload=TerminalOutcome(outcome="refunded"))
    for eid in (event.event_id, event.event_id, uuid4()):
        await process(engine, "notifications", event.model_copy(update={"event_id": eid}))
    if expired:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE external_jobs SET created_at=now()-interval '25 hours'"))
    calls = []
    def provider(req):
        calls.append(req.headers["Idempotency-Key"])
        assert b'reviewer@example.org' in req.content
        return httpx.Response(200, json={"id": "mail_demo"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        assert await deliver_one(engine, "notifications", http)
        assert not await deliver_one(engine, "notifications", http)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM notifications")) == 1
        status, ref = (await conn.execute(text("SELECT status,provider_id FROM external_jobs"))).one()
    assert (status, ref) == (("review", None) if expired else ("done", "mail_demo"))
    assert calls == ([] if expired else [f"notice-{event.claim_id}-refunded"])


async def test_email_retry_after_provider_error_uses_original_key(databases, monkeypatch):
    engine = await databases("notifications")
    monkeypatch.setenv("EMAIL_DELIVERY", "resend")
    monkeypatch.setenv("RESEND_FROM", "sender@example.org")
    monkeypatch.setenv("RESEND_TO", "reviewer@example.org")
    monkeypatch.setenv("RESEND_API_KEY", "fixture")
    monkeypatch.setenv("ADMIN_TOKEN", "fixture-admin")
    event = Terminal(claim_id=uuid4(), correlation_id=uuid4(), payload=TerminalOutcome(outcome="failed"))
    await process(engine, "notifications", event)
    keys = []

    def provider(req):
        keys.append(req.headers["Idempotency-Key"])
        if len(keys) <= 6:
            raise httpx.ReadTimeout("provider reply unknown")
        return httpx.Response(200, json={"id": "accepted"})

    app = FastAPI()
    app.include_router(job_router(engine))
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        for _ in range(6):
            await due(engine)
            assert await deliver_one(engine, "notifications", http)
        assert not await deliver_one(engine, "notifications", http)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as admin:
            path = "/admin/provider-jobs"
            assert (await admin.get(path)).status_code == 403
            admin.headers["X-Admin-Token"] = "fixture-admin"
            review = (await admin.get(path)).json()[0]
            assert review["status"] == "review" and review["errors"] == 6
            assert (await admin.post(f"{path}/{review['job_key']}/retry")).status_code == 202
        assert await deliver_one(engine, "notifications", http)
    assert len(keys) == 7 and len(set(keys)) == 1
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT provider_id FROM external_jobs")) == "accepted"
