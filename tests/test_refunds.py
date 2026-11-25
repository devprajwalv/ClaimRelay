from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from relay.broker import channel, publish
from relay.events import RefundRequested, Request
from relay.outbox import publish_one
from relay.refunds.api import create_app
from relay.worker import consume


@pytest.mark.parametrize("decline", [False, True])
async def test_refund_duplicate_windows(databases, decline):
    refunds = await databases("refunds")
    claim_id = uuid4()
    event = RefundRequested(claim_id=claim_id, correlation_id=claim_id,
                            payload=Request(amount_paise=500, simulate_decline=decline))
    prefix = "test." + uuid4().hex + "."
    async with channel() as ch:
        queue = await ch.declare_queue(prefix + "refunds", durable=True)
        try:
            # A producer can publish the same envelope twice. A business retry may have a new ID.
            for envelope in (event, event, event.model_copy(update={"event_id": uuid4()})):
                await publish(ch, queue.name, envelope.model_dump_json().encode())
                await consume(refunds, "refunds", await queue.get(timeout=3), ch)
            assert await publish_one(refunds, ch, prefix)
            assert not await publish_one(refunds, ch, prefix)
            await (await ch.get_queue(prefix + "claims")).delete(if_empty=False)
        finally:
            await queue.delete()
    async with refunds.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM refunds")) == 1
        assert await conn.scalar(text("SELECT count(*) FROM processed_events")) == 2
    async with AsyncClient(transport=ASGITransport(app=create_app(refunds)), base_url="http://test") as http:
        assert (await http.get(f"/refunds/{claim_id}")).json()["outcome"] == ("declined" if decline else "succeeded")
