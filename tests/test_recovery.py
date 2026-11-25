import os
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from relay.broker import channel, publish
from relay.events import RefundRequested, Request
from relay.recovery import admin_router, archive
from relay.worker import MAX_ATTEMPTS, consume


@pytest.mark.parametrize("recover_early", [True, False])
async def test_retry_and_replay(databases, recover_early):
    engine = await databases("refunds")
    prefix = "test." + uuid4().hex + "."
    event = RefundRequested(claim_id=uuid4(), correlation_id=uuid4(),
                            payload=Request(amount_paise=500, simulate_decline=False))
    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE refunds ADD CONSTRAINT simulate_outage CHECK (false) NOT VALID"))
    async with channel() as ch:
        queue = await ch.declare_queue(prefix + "refunds", durable=True)
        dead = await ch.declare_queue(queue.name + ".dead", durable=True)
        try:
            await publish(ch, queue.name, event.model_dump_json().encode())
            await consume(engine, "refunds", await queue.get(timeout=3), ch)
            if not recover_early:
                for _ in range(MAX_ATTEMPTS - 1):
                    await consume(engine, "refunds", await queue.get(timeout=3), ch)
            async with engine.begin() as conn:
                assert await conn.scalar(text("SELECT count(*) FROM processed_events")) == 0
                await conn.execute(text("ALTER TABLE refunds DROP CONSTRAINT simulate_outage"))
            if recover_early:
                retry = await queue.get(timeout=3)
                assert retry.headers["attempt"] == 2
                await consume(engine, "refunds", retry, ch)
            else:
                failure = await dead.get(timeout=3)
                assert failure.headers["attempt"] == MAX_ATTEMPTS
                assert "IntegrityError" in failure.headers["diagnostic"]
                await archive(engine, failure)
                available = False

                @asynccontextmanager
                async def connect():
                    if not available:
                        raise ConnectionError("broker offline")
                    yield ch

                app = FastAPI()
                app.include_router(admin_router(engine, "refunds", prefix, connect))
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
                    assert (await http.get("/admin/failures")).status_code == 403
                    http.headers["X-Admin-Token"] = os.environ["ADMIN_TOKEN"]
                    items = (await http.get("/admin/failures")).json()
                    url = "/admin/failures/" + items[0]["id"]
                    assert (await http.post(url + "/replay")).status_code == 503
                    available = True
                    for _ in range(2):
                        response = await http.post(url + "/replay")
                        assert response.json()["event_id"] == str(event.event_id)
                        msg = await queue.get(timeout=3)
                        assert msg.body == event.model_dump_json().encode()
                        await consume(engine, "refunds", msg, ch)
                    runs = (await http.get(url)).json()["replays"]
                    assert [r["status"] for r in runs] == ["unconfirmed", "confirmed", "confirmed"]
                await publish(ch, queue.name, b"invalid")
                await consume(engine, "refunds", await queue.get(timeout=3), ch)
                invalid = await dead.get(timeout=3)
                assert invalid.headers["attempt"] == 1
                await archive(engine, invalid)
        finally:
            await dead.delete(if_empty=False)
            await queue.delete(if_empty=False)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM refunds")) == 1
        assert await conn.scalar(text("SELECT count(*) FROM outbox")) == 1
