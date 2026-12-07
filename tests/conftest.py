from contextlib import AsyncExitStack, asynccontextmanager
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from relay.claims.api import create_app
from relay.db import database
from relay.migrate import migrate


@asynccontextmanager
async def test_database(service, revision="head"):
    # A fresh schema per test keeps migrations, inboxes and business data isolated.
    schema = "test_" + uuid4().hex
    owner = database(service)
    engine = create_async_engine(owner.url, connect_args={"server_settings": {"search_path": schema}})
    async with owner.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync: migrate(service, sync, revision))
        yield engine
    finally:
        await engine.dispose()
        async with owner.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await owner.dispose()


@pytest.fixture
async def databases():
    async with AsyncExitStack() as stack:
        async def make(service, revision="head"):
            return await stack.enter_async_context(test_database(service, revision))
        yield make


@pytest.fixture
async def claims(databases):
    return await databases("claims")


@pytest.fixture
async def client(claims):
    async with AsyncClient(transport=ASGITransport(app=create_app(claims)), base_url="http://test") as http:
        yield http
