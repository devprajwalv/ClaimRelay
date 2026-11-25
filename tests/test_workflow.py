from uuid import uuid4

import pytest
from sqlalchemy import text

from relay.broker import channel
from relay.outbox import publish_one
from relay.worker import consume


async def hop(ch, prefix, sender, receiver, service):
    assert await publish_one(sender, ch, prefix), f"Missing outbox event for {service}"
    queue = await ch.get_queue(prefix + service)
    await consume(receiver, service, await queue.get(timeout=4))


@pytest.mark.parametrize("amount,expected", [(2500, "refunded"), (1000001, "failed")])
async def test_workflow(client, claims, databases, amount, expected):
    budget = await databases("budget")
    refunds = await databases("refunds")
    claim = (await client.post("/claims", json={"amount_paise": amount})).json()
    url = f"/claims/{claim['id']}"
    assert (await client.post(url + "/approve")).json()["state"] == "budget_pending"
    prefix = "test." + uuid4().hex + "."
    async with channel() as ch:
        try:
            await hop(ch, prefix, claims, budget, "budget")
            async with refunds.connect() as conn:
                assert await conn.scalar(text("SELECT count(*) FROM refunds")) == 0
            await hop(ch, prefix, budget, claims, "claims")
            if expected == "refunded":
                await hop(ch, prefix, claims, refunds, "refunds")
                await hop(ch, prefix, refunds, claims, "claims")
                assert (await client.get(url)).json()["state"] == "consume_pending"
                await hop(ch, prefix, claims, budget, "budget")
                await hop(ch, prefix, budget, claims, "claims")
        finally:
            for name in ("claims", "budget", "refunds"):
                await (await ch.declare_queue(prefix + name, durable=True)).delete(if_empty=False)
    result = (await client.get(url)).json()
    assert result["state"] == expected
    async with refunds.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM refunds")) == int(expected == "refunded")
    async with budget.connect() as conn:
        if expected == "refunded":
            assert await conn.scalar(text("SELECT status FROM reservations")) == "consumed"
            assert await conn.scalar(text("SELECT available_paise FROM budget")) == 1000000 - amount
        else:
            assert result["failure_reason"] == "Insufficient refund budget"
            assert await conn.scalar(text("SELECT available_paise FROM budget")) == 1000000
