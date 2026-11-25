from alembic import op

from relay.messaging_schema import INBOX_V1, OUTBOX_V1, PENDING_V1

revision = "b001"
down_revision = None
branch_labels = depends_on = None


def upgrade():
    op.execute(INBOX_V1)
    op.execute(OUTBOX_V1)
    op.execute(PENDING_V1)
    op.execute("""CREATE TABLE budget (
        id integer PRIMARY KEY CHECK (id = 1),
        available_paise bigint NOT NULL CHECK (available_paise >= 0)
    )""")
    op.execute("""CREATE TABLE reservations (
        claim_id uuid PRIMARY KEY,
        amount_paise bigint NOT NULL CHECK (amount_paise > 0),
        status text NOT NULL CHECK (status IN ('held', 'rejected', 'consumed', 'released'))
    )""")

    op.execute("INSERT INTO budget (id, available_paise) VALUES (1, 1000000)")


def downgrade():
    op.drop_table("reservations")
    op.drop_table("budget")
    op.drop_table("outbox")
    op.drop_table("processed_events")
