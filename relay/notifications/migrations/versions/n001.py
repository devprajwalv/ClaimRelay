from alembic import op

from relay.messaging_schema import INBOX_V1

revision = "n001"
down_revision = None
branch_labels = depends_on = None


def upgrade():
    op.execute(INBOX_V1)
    op.execute("""CREATE TABLE notifications (
        claim_id uuid NOT NULL,
        outcome text NOT NULL CHECK (outcome IN ('refunded', 'failed')),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (claim_id, outcome)
    )""")


def downgrade():
    op.drop_table("notifications")
    op.drop_table("processed_events")
