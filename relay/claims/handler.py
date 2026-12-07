from sqlalchemy import text

from relay.events import (Consume, Consumed, RefundCompleted, RefundRequested, Release, Released,
                          Request, Reserved, Terminal, TerminalOutcome)
from relay.outbox import emit


async def handle(conn, event):
    row = (await conn.execute(text("SELECT * FROM claims WHERE id=:id FOR UPDATE"),
                              {"id": event.claim_id})).mappings().one_or_none()
    if row is None:
        return
    state = row["state"]
    reason = None
    followup = None
    ids = {"claim_id": event.claim_id, "correlation_id": event.correlation_id}
    if isinstance(event, Reserved) and state == "budget_pending":
        if event.payload.accepted:
            state = "refund_pending"
            followup = RefundRequested(**ids, payload=Request(amount_rupees=row["amount_rupees"],
                                                               simulate_decline=row["simulate_decline"],
                                                               payment_intent=row["payment_intent"]))
        else:
            state, reason = "failed", "Insufficient refund budget"
    elif isinstance(event, RefundCompleted) and state == "refund_pending":
        if event.payload.outcome == "declined":
            if row["saga_version"] == 1:
                state, reason = "failed", "Simulated refund declined"
            else:
                state, followup = "release_pending", Release(**ids)
        elif row["saga_version"] == 1:
            state = "refunded"
        else:
            state, followup = "consume_pending", Consume(**ids)
    elif isinstance(event, Released) and state == "release_pending":
        state = "failed"
        reason = "Stripe sandbox refund declined" if row["payment_intent"] else "Simulated refund declined"
    elif isinstance(event, Consumed) and state == "consume_pending":
        state = "refunded"
    else:
        return
    await conn.execute(text("UPDATE claims SET state=:state, failure_reason=:reason WHERE id=:id"),
                       {"id": event.claim_id, "state": state, "reason": reason})
    if state in {"refunded", "failed"}:
        followup = Terminal(**ids, payload=TerminalOutcome(outcome=state))
    if followup:
        await emit(conn, followup)
