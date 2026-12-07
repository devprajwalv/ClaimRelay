"""Run a service's Alembic history against its own database."""
import argparse
import asyncio
from pathlib import Path

from alembic import command, context
from alembic.config import Config

from relay.db import database


def migrate(service, connection, revision="head"):
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / service / "migrations"))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


def run_environment():
    context.configure(connection=context.config.attributes["connection"])
    with context.begin_transaction():
        context.run_migrations()


async def upgrade(service):
    engine = database(service)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync: migrate(service, sync))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=["claims", "refunds", "budget", "notifications"])
    asyncio.run(upgrade(parser.parse_args().service))
