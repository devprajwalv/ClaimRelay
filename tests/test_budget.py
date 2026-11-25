import asyncio
from uuid import uuid4

from sqlalchemy import text

from relay.events import Request, Reserve
from relay.worker import process


async def test_competing_reservations(databases):
    budget = await databases("budget")
    requests = [Reserve(claim_id=uuid4(), correlation_id=uuid4(),
                        payload=Request(amount_paise=700000, simulate_decline=False)) for _ in range(6)]
    await asyncio.gather(*(process(budget, "budget", req) for req in requests))
    await process(budget, "budget", requests[0].model_copy(update={"event_id": uuid4()}))
    async with budget.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM reservations WHERE status='held'")) == 1
        assert await conn.scalar(text("SELECT count(*) FROM reservations WHERE status='rejected'")) == 5
        assert await conn.scalar(text("SELECT available_paise FROM budget")) == 300000
