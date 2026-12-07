import asyncio
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import text

from relay.events import Release, Request, Reserve
from relay.worker import process


def reservation(id, amount):
    return Reserve(claim_id=id, correlation_id=uuid4(), payload=Request(amount_rupees=amount, simulate_decline=False))


async def test_small_claim_can_finish_while_another_bucket_is_locked(databases):
    engine = await databases("budget")
    async with engine.begin() as lock:
        await lock.execute(text("SELECT id FROM budget WHERE id=1 FOR UPDATE"))
        # UUID int 1 chooses bucket 2. A single shared balance row would block here.
        await asyncio.wait_for(process(engine, "budget", reservation(UUID(int=1), Decimal('12.50'))), timeout=3)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT bucket FROM reservation_parts")) == 2


async def test_full_balance_across_buckets_and_exact_release(databases):
    engine = await databases("budget")
    event = reservation(uuid4(), 10000)
    await process(engine, "budget", event)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM reservation_parts")) == 16
        assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == 0
    for _ in range(2):
        await process(engine, "budget", Release(claim_id=event.claim_id, correlation_id=event.correlation_id))
    async with engine.connect() as conn:
        balances = (await conn.execute(text("SELECT available_rupees FROM budget"))).scalars().all()
        assert balances == [625] * 16


async def test_migration_preserves_spending_and_legacy_hold(databases):
    from relay.migrate import migrate

    engine = await databases("budget", "b003")
    claim = uuid4()
    async with engine.begin() as conn:
        # 50,000 already consumed, 12,345 held before the upgrade.
        await conn.execute(text("UPDATE budget SET available_paise=937655"))
        await conn.execute(text("""
            INSERT INTO reservations VALUES (:id,12345,'held')
        """), {"id": claim})
        await conn.run_sync(lambda sync: migrate("budget", sync))
        assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == Decimal("9376.55")
    await process(engine, "budget", Release(claim_id=claim, correlation_id=claim))
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT sum(available_rupees) FROM budget")) == 9500
