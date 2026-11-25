from uuid import uuid4

from sqlalchemy import text

from relay.broker import channel
from relay.outbox import publish_one
from relay.worker import consume


async def hop(ch, prefix, sender, receiver, service):
    assert await publish_one(sender, ch, prefix), f"Missing outbox event for {service}"
    queue = await ch.get_queue(prefix + service)
    msg = await queue.get(timeout=4)
    await consume(receiver, service, msg)


async def test_workflow(client, claims, databases):
    refunds = await databases("refunds")
    claim = (await client.post("/claims", json={"amount_paise": 2500})).json()
    url = f"/claims/{claim['id']}"
    assert (await client.post(url + "/approve")).status_code == 202
    prefix = "test." + uuid4().hex + "."
    async with channel() as ch:
        try:
            await hop(ch, prefix, claims, refunds, "refunds")
            await hop(ch, prefix, refunds, claims, "claims")
        finally:
            for name in ("claims", "refunds"):
                await (await ch.declare_queue(prefix + name, durable=True)).delete(if_empty=False)
    assert (await client.get(url)).json()["state"] == "refunded"
    async with refunds.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM refunds")) == 1
