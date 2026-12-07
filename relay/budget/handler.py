from sqlalchemy import text

from relay.events import Consume, Consumed, Release, Released, ReservationDecision, Reserve, Reserved
from relay.outbox import emit


async def allocate(conn, claim_id, amount):
    preferred = 1 + claim_id.int % 16
    # Most small claims lock one row. For a large claim, acquire all rows in
    # the same order as releases, and combine funds across buckets.
    async with conn.begin_nested() as fast:
        taken = await conn.scalar(text("""
            UPDATE budget SET available_rupees=available_rupees-:amount
            WHERE id=:bucket AND available_rupees >= :amount RETURNING id
        """), {"bucket": preferred, "amount": amount})
        if taken:
            return [{"id": claim_id, "bucket": preferred, "amount": amount}]
        await fast.rollback()

    rows = (await conn.execute(text("""
        SELECT id,available_rupees FROM budget ORDER BY id FOR UPDATE
    """))).all()
    if sum(row.available_rupees for row in rows) < amount:
        return []
    parts = []
    for bucket, available in rows:
        take = min(available, amount)
        if take:
            parts.append({"id": claim_id, "bucket": bucket, "amount": take})
            amount -= take
        if amount == 0:
            break
    await conn.execute(text("UPDATE budget SET available_rupees=available_rupees-:amount WHERE id=:bucket"), parts)
    return parts


async def reserve(conn, event):
    args = {"id": event.claim_id, "amount": event.payload.amount_rupees}
    inserted = await conn.scalar(text("""
        INSERT INTO reservations (claim_id, amount_rupees, status)
        VALUES (:id, :amount, 'held') ON CONFLICT DO NOTHING RETURNING claim_id
    """), args)
    if not inserted:
        return
    parts = await allocate(conn, event.claim_id, args["amount"])
    if parts:
        await conn.execute(text("INSERT INTO reservation_parts VALUES (:id,:bucket,:amount)"), parts)
    else:
        await conn.execute(text("UPDATE reservations SET status='rejected' WHERE claim_id=:id"), args)
    await emit(conn, Reserved(claim_id=event.claim_id, correlation_id=event.correlation_id,
                              payload=ReservationDecision(accepted=bool(parts))))


async def handle(conn, event):
    if isinstance(event, Reserve):
        await reserve(conn, event)
    elif isinstance(event, Consume):
        changed = await conn.scalar(text("""
            UPDATE reservations SET status='consumed' WHERE claim_id=:id AND status='held'
            RETURNING claim_id
        """), {"id": event.claim_id})
        if changed:
            await emit(conn, Consumed(claim_id=event.claim_id, correlation_id=event.correlation_id))
    elif isinstance(event, Release):
        amount = await conn.scalar(text("""
            UPDATE reservations SET status='released' WHERE claim_id=:id AND status='held'
            RETURNING amount_rupees
        """), {"id": event.claim_id})
        if amount is not None:
            parts = (await conn.execute(text("""
                SELECT bucket, amount_rupees AS amount FROM reservation_parts
                WHERE claim_id=:id ORDER BY bucket
            """), {"id": event.claim_id})).mappings().all()
            if sum(p["amount"] for p in parts) != amount:
                raise RuntimeError("Reservation allocations do not match the held amount")
            await conn.execute(text("""
                UPDATE budget SET available_rupees=available_rupees+:amount WHERE id=:bucket
            """), [dict(p) for p in parts])
            await emit(conn, Released(claim_id=event.claim_id, correlation_id=event.correlation_id))
