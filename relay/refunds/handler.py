from sqlalchemy import text

from relay.events import Outcome, RefundCompleted, RefundRequested
from relay.outbox import emit
from relay.external import enqueue


async def handle(conn, event: RefundRequested):
    outcome = "declined" if event.payload.simulate_decline else "succeeded"
    intent = event.payload.payment_intent
    if intent:
        outcome = "pending"
    inserted = await conn.scalar(text("""
        INSERT INTO refunds (claim_id, amount_rupees, outcome, payment_intent)
        VALUES (:id, :amount, :outcome, :intent)
        ON CONFLICT (claim_id) DO NOTHING RETURNING claim_id
    """), {"id": event.claim_id, "amount": event.payload.amount_rupees, "outcome": outcome, "intent": intent})
    if not inserted:
        return
    if intent:
        await enqueue(conn, f"refund-{event.claim_id}", event, {"submission_started": False})
    else:
        await emit(conn, RefundCompleted(claim_id=event.claim_id, correlation_id=event.correlation_id,
                                         payload=Outcome(outcome=outcome)))
