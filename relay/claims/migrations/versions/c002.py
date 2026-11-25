from alembic import op

from relay.messaging_schema import OUTBOX_V1, PENDING_V1

revision = "c002"
down_revision = "c001"
branch_labels = depends_on = None


def upgrade():
    op.execute(OUTBOX_V1)
    op.execute(PENDING_V1)


def downgrade():
    op.drop_table("outbox")
