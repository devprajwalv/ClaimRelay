import os
from contextlib import asynccontextmanager

import aio_pika
from aio_pika import DeliveryMode, Message
from pamqp.commands import Basic

from relay.events import routes


@asynccontextmanager
async def channel():
    connection = await aio_pika.connect(
        host=os.getenv("AMQP_HOST", "127.0.0.1"), port=int(os.getenv("AMQP_PORT", "5672")),
        login=os.environ["RABBITMQ_DEFAULT_USER"], password=os.environ["RABBITMQ_DEFAULT_PASS"],
        timeout=5,
    )
    async with connection:
        yield await connection.channel(publisher_confirms=True, on_return_raises=True)


async def publish(ch, queue, body, headers=None):
    await ch.declare_queue(queue, durable=True)
    message = Message(body, content_type="application/json", headers=headers or {},
                      delivery_mode=DeliveryMode.PERSISTENT)
    confirmation = await ch.default_exchange.publish(message, routing_key=queue, mandatory=True, timeout=10)
    if not isinstance(confirmation, Basic.Ack):
        raise RuntimeError(f"Broker did not confirm publication to {queue}")


def destination(event, prefix=""):
    return prefix + routes[event.event_type]
