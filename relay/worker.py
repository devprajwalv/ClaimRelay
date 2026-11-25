import argparse
import asyncio
import logging
from importlib import import_module

from sqlalchemy import text

from relay.broker import channel
from relay.db import database
from relay.events import routes, wire


async def process(engine, service, event):
    if routes[event.event_type] != service:
        raise ValueError(f"{event.event_type} is not handled by {service}")
    handle = import_module(f"relay.{service}.handler").handle
    async with engine.begin() as conn:
        inserted = await conn.scalar(text("""
            INSERT INTO processed_events (event_id) VALUES (:id)
            ON CONFLICT DO NOTHING RETURNING event_id
        """), {"id": event.event_id})
        if inserted:
            await handle(conn, event)


async def consume(engine, service, msg):
    await process(engine, service, wire.validate_json(msg.body))
    await msg.ack()


async def run(service):
    engine = database(service)
    try:
        while True:
            try:
                async with channel() as ch:
                    await ch.set_qos(prefetch_count=1)
                    queue = await ch.declare_queue(service, durable=True)
                    async with queue.iterator() as messages:
                        async for msg in messages:
                            await consume(engine, service, msg)
            except Exception:
                logging.exception("Consumer interrupted")
                await asyncio.sleep(2)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=set(routes.values()))
    asyncio.run(run(parser.parse_args().service))
