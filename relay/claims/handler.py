from sqlalchemy import text


async def handle(conn, event):
    success = event.payload.outcome == "succeeded"
    await conn.execute(text("""
        UPDATE claims SET state=:state, failure_reason=:reason
        WHERE id=:id AND state='refund_pending'
    """), {"id": event.claim_id, "state": "refunded" if success else "failed",
           "reason": None if success else "Simulated refund declined"})
