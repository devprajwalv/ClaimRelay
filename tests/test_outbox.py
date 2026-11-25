import asyncio
from uuid import uuid4

from sqlalchemy import text

from relay.broker import channel, destination
from relay.events import wire
from relay.outbox import publish_one


async def test_concurrent_approval_and_publisher_restart(client, claims):
    claim = (await client.post("/claims", json={"amount_paise": 4000})).json()
    url = f"/claims/{claim['id']}/approve"
    responses = await asyncio.gather(*(client.post(url) for _ in range(10)))
    assert all(r.status_code == 202 and r.json()["state"] == "budget_pending" for r in responses)

    async with claims.connect() as conn:
        pending = await conn.scalar(text("SELECT count(*) FROM outbox WHERE published_at IS NULL"))
    assert pending == 1
    prefix = "test." + uuid4().hex + "."
    async with channel() as ch:
        assert await publish_one(claims, ch, prefix)
        assert not await publish_one(claims, ch, prefix)
        async with claims.connect() as conn:
            row = (await conn.execute(text("SELECT body, published_at FROM outbox"))).one()
            assert row.published_at
            assert await conn.scalar(text("SELECT count(*) FROM outbox WHERE published_at IS NULL")) == 0
        event = wire.validate_python(row.body)
        queue = await ch.get_queue(destination(event, prefix))
        try:
            msg = await queue.get(timeout=3)
            assert wire.validate_json(msg.body) == event
            await msg.ack()
        finally:
            await queue.delete()
