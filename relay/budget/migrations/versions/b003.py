"""Schema revision for budget."""
from alembic import op

revision = "b003"
down_revision = "b002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE outbox ADD COLUMN trace_headers jsonb NOT NULL DEFAULT '{}'""")


def downgrade():
    op.execute("ALTER TABLE outbox DROP COLUMN trace_headers")
