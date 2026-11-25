import os

from dotenv import load_dotenv
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

load_dotenv()


def database(service: str) -> AsyncEngine:
    url = URL.create(
        "postgresql+asyncpg", username=service,
        password=os.environ[f"{service.upper()}_DB_PASSWORD"],
        host=os.getenv("PG_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "55432")), database=service,
    )
    return create_async_engine(url, pool_pre_ping=True)


async def ready(engine: AsyncEngine):
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return {"status": "ready"}
