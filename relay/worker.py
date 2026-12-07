import argparse
import asyncio
import logging
from importlib import import_module

from sqlalchemy import text
from opentelemetry.trace import SpanKind

from relay.telemetry import configure, event_span

from relay.broker import channel, publish
from relay.external import run_deliveries
from relay.recovery import archive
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


MAX_ATTEMPTS = 3


async def consume(engine, service, msg, ch):
    headers = dict(msg.headers)
    attempt = headers.get("attempt", 1)
    try:
        if type(attempt) is not int or not 1 <= attempt <= MAX_ATTEMPTS:
            attempt = 1
            raise ValueError("Invalid delivery attempt header")
        event = wire.validate_json(msg.body)
        with event_span("process " + event.event_type, service, event, SpanKind.CONSUMER, headers):
            await process(engine, service, event)
    except Exception as exc:
        diagnostic = f"{type(exc).__name__}: {str(exc).splitlines()[0][:500]}"
        if isinstance(exc, ValueError) or attempt >= MAX_ATTEMPTS:
            headers.update(attempt=attempt, diagnostic=diagnostic)
            await publish(ch, msg.routing_key + ".dead", msg.body, headers)
        else:
            await asyncio.sleep(0.25 * 2 ** (attempt - 1))
            headers["attempt"] = attempt + 1
            await publish(ch, msg.routing_key, msg.body, headers)
    await msg.ack()


async def listen(ch, name, callback):
    queue = await ch.declare_queue(name, durable=True)
    async with queue.iterator() as messages:
        async for msg in messages:
            await callback(msg)


async def run(service):
    configure(service, "worker")
    engine = database(service)
    try:
        while True:
            try:
                async with channel() as ch:
                    await ch.set_qos(prefetch_count=1)
                    async with asyncio.TaskGroup() as tasks:
                        if service in {"refunds", "notifications"}:
                            tasks.create_task(run_deliveries(engine, service))
                        tasks.create_task(listen(ch, service, lambda msg: consume(engine, service, msg, ch)))
                        tasks.create_task(listen(ch, service + ".dead", lambda msg: archive(engine, msg)))
            except Exception:
                logging.exception("Consumer interrupted")
                await asyncio.sleep(2)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=set(routes.values()))
    asyncio.run(run(parser.parse_args().service))
