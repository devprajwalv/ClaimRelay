import argparse
import asyncio
import logging
import json

from opentelemetry.trace import SpanKind

from sqlalchemy import text

from relay.broker import channel, destination, publish
from relay.db import database
from relay.events import wire
from relay.telemetry import carrier, configure, event_span


async def emit(conn, event):
    await conn.execute(text("""
        INSERT INTO outbox (event_id, body, trace_headers)
        VALUES (:id, CAST(:body AS jsonb), CAST(:headers AS jsonb))
    """), {"id": event.event_id, "body": event.model_dump_json(), "headers": json.dumps(carrier())})


async def publish_one(engine, ch, prefix=""):
    async with engine.begin() as conn:
        row = (await conn.execute(text("""
            SELECT event_id, body, trace_headers FROM outbox WHERE published_at IS NULL
            ORDER BY created_at, event_id LIMIT 1 FOR UPDATE SKIP LOCKED
        """))).mappings().one_or_none()
        if row is None:
            return False
        event = wire.validate_python(row["body"])
        with event_span("publish " + event.event_type, engine.url.username, event, SpanKind.PRODUCER,
                        row["trace_headers"]):
            await publish(ch, destination(event, prefix), event.model_dump_json().encode(), carrier())
        await conn.execute(text("UPDATE outbox SET published_at=now() WHERE event_id=:id"),
                           {"id": event.event_id})
    return True


async def run(service):
    configure(service, "publisher")
    engine = database(service)
    try:
        while True:
            try:
                async with channel() as ch:
                    while True:
                        if not await publish_one(engine, ch):
                            await asyncio.sleep(0.2)
            except Exception:
                logging.exception("Outbox publisher interrupted")
                await asyncio.sleep(2)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service")
    asyncio.run(run(parser.parse_args().service))
