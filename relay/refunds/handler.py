from sqlalchemy import text

from relay.events import Outcome, RefundCompleted, RefundRequested
from relay.outbox import emit


async def handle(conn, event: RefundRequested):
    outcome = "declined" if event.payload.simulate_decline else "succeeded"
    inserted = await conn.scalar(text("""
        INSERT INTO refunds (claim_id, amount_paise, outcome) VALUES (:id, :amount, :outcome)
        ON CONFLICT (claim_id) DO NOTHING RETURNING claim_id
    """), {"id": event.claim_id, "amount": event.payload.amount_paise, "outcome": outcome})
    if inserted:
        await emit(conn, RefundCompleted(claim_id=event.claim_id, correlation_id=event.correlation_id,
                                         payload=Outcome(outcome=outcome)))
