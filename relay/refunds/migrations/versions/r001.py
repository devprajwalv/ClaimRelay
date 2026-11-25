from alembic import op

from relay.messaging_schema import INBOX_V1, OUTBOX_V1, PENDING_V1

revision = "r001"
down_revision = None
branch_labels = depends_on = None


def upgrade():
    op.execute(INBOX_V1)
    op.execute(OUTBOX_V1)
    op.execute(PENDING_V1)
    op.execute("""CREATE TABLE refunds (
        claim_id uuid PRIMARY KEY,
        amount_paise bigint NOT NULL CHECK (amount_paise > 0),
        outcome text NOT NULL CHECK (outcome IN ('succeeded', 'declined')),
        created_at timestamptz NOT NULL DEFAULT now()
    )""")

def downgrade():
    op.drop_table("refunds")
    op.drop_table("outbox")
    op.drop_table("processed_events")
