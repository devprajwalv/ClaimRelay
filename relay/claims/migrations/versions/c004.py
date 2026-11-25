"""Schema revision for claims."""
from alembic import op

revision = "c004"
down_revision = "c003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE claims ADD COLUMN saga_version int NOT NULL DEFAULT 1""")


def downgrade():
    op.execute("ALTER TABLE claims DROP COLUMN saga_version")
