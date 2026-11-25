from uuid import uuid4

import pytest
from sqlalchemy import text

from relay import outbox
from relay.broker import channel, publish
from relay.events import RefundRequested, Request, wire
from relay.worker import consume, process


async def test_both_commit_gaps(claims, databases, monkeypatch):
    refunds = await databases("refunds")
    prefix = "test." + uuid4().hex + "."
    event = RefundRequested(claim_id=uuid4(), correlation_id=uuid4(),
                            payload=Request(amount_paise=1600, simulate_decline=False))
    async with claims.begin() as conn:
        await outbox.emit(conn, event)

    async def crash_after_confirm(*args):
        await publish(*args)
        raise ConnectionError("publisher exited before SQL commit")

    async with channel() as ch:
        queue = await ch.declare_queue(prefix + "refunds", durable=True)
        try:
            with monkeypatch.context() as patch:
                patch.setattr(outbox, "publish", crash_after_confirm)
                with pytest.raises(ConnectionError):
                    await outbox.publish_one(claims, ch, prefix)
            assert await outbox.publish_one(claims, ch, prefix)
            async with channel() as interrupted:
                delivery = await (await interrupted.get_queue(queue.name)).get(timeout=3)
                await process(refunds, "refunds", wire.validate_json(delivery.body))
                # Closing this connection before ack forces a real RabbitMQ redelivery.
            deliveries = [await queue.get(timeout=3), await queue.get(timeout=3)]
            assert any(msg.redelivered for msg in deliveries)
            for msg in deliveries:
                assert wire.validate_json(msg.body).event_id == event.event_id
                await consume(refunds, "refunds", msg, ch)
        finally:
            await queue.delete(if_empty=False)
    async with refunds.connect() as conn:
        for table in ("refunds", "processed_events", "outbox"):
            assert await conn.scalar(text(f"SELECT count(*) FROM {table}")) == 1
