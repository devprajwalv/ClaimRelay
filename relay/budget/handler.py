from sqlalchemy import text

from relay.events import Consume, Consumed, Release, Released, ReservationDecision, Reserve, Reserved
from relay.outbox import emit


async def reserve(conn, event):
    args = {"id": event.claim_id, "amount": event.payload.amount_paise}
    inserted = await conn.scalar(text("""
        INSERT INTO reservations (claim_id, amount_paise, status)
        VALUES (:id, :amount, 'held') ON CONFLICT DO NOTHING RETURNING claim_id
    """), args)
    if not inserted:
        return
    balance = await conn.scalar(text("""
        UPDATE budget SET available_paise=available_paise-:amount
        WHERE id=1 AND available_paise >= :amount RETURNING available_paise
    """), args)
    if balance is None:
        await conn.execute(text("UPDATE reservations SET status='rejected' WHERE claim_id=:id"), args)
    await emit(conn, Reserved(claim_id=event.claim_id, correlation_id=event.correlation_id,
                              payload=ReservationDecision(accepted=balance is not None)))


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
            RETURNING amount_paise
        """), {"id": event.claim_id})
        if amount is not None:
            await conn.execute(text("UPDATE budget SET available_paise=available_paise+:amount WHERE id=1"),
                               {"amount": amount})
            await emit(conn, Released(claim_id=event.claim_id, correlation_id=event.correlation_id))
