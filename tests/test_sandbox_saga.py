"""HTTP submission, real RabbitMQ and service databases; isolated external HTTP."""
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from relay.broker import channel
from relay.external import deliver_one
from relay.outbox import publish_one
from relay.worker import consume


@pytest.mark.parametrize("approved", [True, False])
async def test_external_refund_and_email(client, claims, databases, monkeypatch, approved):
    monkeypatch.setenv("STRIPE_SANDBOX_ENABLED", "1")
    monkeypatch.setenv("STRIPE_TEST_KEY", "sk_test_fixture")
    monkeypatch.setenv("EMAIL_DELIVERY", "resend")
    monkeypatch.setenv("RESEND_FROM", "demo@example.org")
    monkeypatch.setenv("RESEND_TO", "reviewer@example.org")
    monkeypatch.setenv("RESEND_API_KEY", "test_key")
    engines = {"claims": claims}
    for service in ("budget", "refunds", "notifications"):
        engines[service] = await databases(service)
    submitted = await client.post("/claims", json={"amount_rupees": 500, "payment_intent": "pi_demo"})
    claim = submitted.json()["id"]
    emails = []
    def provider(req):
        if req.url.host == "api.resend.com":
            emails.append(json.loads(req.content))
            return httpx.Response(200, json={"id": "mail_demo"})
        if req.url.path.endswith("/payment_intents/pi_demo"):
            return httpx.Response(200, json={"livemode": False, "status": "succeeded", "currency":"inr",
                                             "amount_received": 50000})
        if req.method == "GET":
            return httpx.Response(200, json={"has_more": False, "data":[]})
        assert req.url.path == "/v1/refunds" and req.headers["Idempotency-Key"] == "refund-" + claim
        assert b"amount=50000" in req.content
        return httpx.Response(200, json={"status": "succeeded" if approved else "failed", "amount":50000,
            "id":"re_demo", "metadata":{"claim_id":claim}, "payment_intent":"pi_demo", "currency":"inr"})

    prefix = "test." + uuid4().hex + "."
    url = "/claims/" + claim
    assert (await client.post(url + "/approve")).status_code == 202
    async with channel() as ch, httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        queues = {s: await ch.declare_queue(prefix+s, durable=True) for s in engines}
        async def hop(src, dst):
            assert await publish_one(engines[src], ch, prefix)
            msg = await queues[dst].get(timeout=4)
            await consume(engines[dst], dst, msg, ch)
        try:
            await hop("claims", "budget")
            await hop("budget", "claims")
            await hop("claims", "refunds")
            assert await deliver_one(engines["refunds"], "refunds", http)
            assert await deliver_one(engines["refunds"], "refunds", http)
            await hop("refunds", "claims")
            await hop("claims", "budget")
            await hop("budget", "claims")
            await hop("claims", "notifications")
            assert await deliver_one(engines["notifications"], "notifications", http)
        finally:
            for q in queues.values():
                await q.delete(if_empty=False)
    result = (await client.get(url)).json()
    assert result["state"] == ("refunded" if approved else "failed")
    assert result["failure_reason"] == (None if approved else "Stripe sandbox refund declined")
    assert len(emails) == 1 and result["state"] in emails[0]["text"]
    async with engines["budget"].connect() as conn:
        assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == (9500 if approved else 10000)
