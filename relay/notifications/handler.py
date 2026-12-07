import os

from sqlalchemy import text
from relay.external import enqueue


async def handle(conn, event):
    inserted = await conn.scalar(text("""
        INSERT INTO notifications (claim_id, outcome) VALUES (:id, :outcome)
        ON CONFLICT DO NOTHING RETURNING claim_id
    """), {"id": event.claim_id, "outcome": event.payload.outcome})
    if inserted and os.getenv("EMAIL_DELIVERY") == "resend":
        sender, recipient = os.getenv("RESEND_FROM"), os.getenv("RESEND_TO")
        if not sender or not recipient:
            raise RuntimeError("Configure RESEND_FROM and RESEND_TO before enabling email")
        await enqueue(conn, f"notice-{event.claim_id}-{event.payload.outcome}", event,
                      {"from": sender, "to": recipient})
