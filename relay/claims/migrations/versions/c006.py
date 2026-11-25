"""Schema revision for claims."""
from alembic import op

revision = "c006"
down_revision = "c005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE outbox ADD COLUMN trace_headers jsonb NOT NULL DEFAULT '{}'""")


def downgrade():
    op.execute("ALTER TABLE outbox DROP COLUMN trace_headers")
