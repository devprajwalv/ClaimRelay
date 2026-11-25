from alembic import op

from relay.messaging_schema import INBOX_V1

revision = "c003"
down_revision = "c002"
branch_labels = depends_on = None


def upgrade():
    op.execute(INBOX_V1)


def downgrade():
    op.drop_table("processed_events")
