from uuid import uuid4

import pytest
from sqlalchemy import text

from relay.broker import channel
from relay.outbox import publish_one
from relay.worker import consume, process
from relay.events import Release, Reserved, ReservationDecision, Terminal, TerminalOutcome


async def hop(ch, prefix, sender, receiver, service):
    assert await publish_one(sender, ch, prefix), f"Missing outbox event for {service}"
    queue = await ch.get_queue(prefix + service)
    await consume(receiver, service, await queue.get(timeout=4), ch)


@pytest.mark.parametrize("amount,decline,expected", [(25, False, "refunded"), (10001, False, "failed"),
                                                    (25, True, "failed")])
async def test_workflow(client, claims, databases, amount, decline, expected):
    budget = await databases("budget")
    refunds = await databases("refunds")
    notices = await databases("notifications")
    claim = (await client.post("/claims", json={"amount_rupees": amount, "simulate_decline": decline})).json()
    url = f"/claims/{claim['id']}"
    assert (await client.post(url + "/approve")).json()["state"] == "budget_pending"
    prefix = "test." + uuid4().hex + "."
    async with channel() as ch:
        try:
            await hop(ch, prefix, claims, budget, "budget")
            async with refunds.connect() as conn:
                assert await conn.scalar(text("SELECT count(*) FROM refunds")) == 0
            await hop(ch, prefix, budget, claims, "claims")
            if amount <= 10000:
                await hop(ch, prefix, claims, refunds, "refunds")
                await hop(ch, prefix, refunds, claims, "claims")
                assert (await client.get(url)).json()["state"] == ("release_pending" if decline else "consume_pending")
                await hop(ch, prefix, claims, budget, "budget")
                await hop(ch, prefix, budget, claims, "claims")
            await hop(ch, prefix, claims, notices, "notifications")
        finally:
            for name in ("claims", "budget", "refunds", "notifications"):
                await (await ch.declare_queue(prefix + name, durable=True)).delete(if_empty=False)
    ids = {"claim_id": claim["id"], "correlation_id": claim["id"]}
    # Fresh envelope IDs exercise business-level uniqueness and stale transition guards.
    await process(notices, "notifications", Terminal(**ids, payload=TerminalOutcome(outcome=expected)))
    await process(claims, "claims", Reserved(**ids, payload=ReservationDecision(accepted=True)))
    await process(budget, "budget", Release(**ids))
    async with notices.connect() as conn:
        assert (await conn.execute(text("SELECT outcome FROM notifications"))).scalars().all() == [expected]
    result = (await client.get(url)).json()
    assert result["state"] == expected
    async with refunds.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM refunds")) == int(amount <= 10000)
    async with budget.connect() as conn:
        if expected == "refunded":
            assert await conn.scalar(text("SELECT status FROM reservations")) == "consumed"
            assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == 10000 - amount
        elif decline:
            assert result["failure_reason"] == "Simulated refund declined"
            assert await conn.scalar(text("SELECT status FROM reservations")) == "released"
            assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == 10000
        else:
            assert result["failure_reason"] == "Insufficient refund budget"
            assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == 10000
