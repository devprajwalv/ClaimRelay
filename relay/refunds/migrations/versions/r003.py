"""Schema revision for refunds."""
from alembic import op

revision = "r003"
down_revision = "r002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE outbox ADD COLUMN trace_headers jsonb NOT NULL DEFAULT '{}'""")


def downgrade():
    op.execute("ALTER TABLE outbox DROP COLUMN trace_headers")
