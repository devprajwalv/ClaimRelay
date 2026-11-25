from alembic import op

from relay.messaging_schema import FAILURES_V1, REPLAYS_V1

revision = "r002"
down_revision = "r001"
branch_labels = depends_on = None


def upgrade():
    op.execute(FAILURES_V1)
    op.execute(REPLAYS_V1)


def downgrade():
    op.drop_table("replay_attempts")
    op.drop_table("failed_messages")
