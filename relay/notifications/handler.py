from sqlalchemy import text


async def handle(conn, event):
    await conn.execute(text("""
        INSERT INTO notifications (claim_id, outcome) VALUES (:id, :outcome)
        ON CONFLICT DO NOTHING
    """), {"id": event.claim_id, "outcome": event.payload.outcome})
