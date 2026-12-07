"""Store INR transactions as exact rupee amounts."""
from alembic import op

revision = "c008"
down_revision = "c007"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE claims ALTER COLUMN amount_paise TYPE numeric(19,2) USING (amount_paise * 0.01)")
    op.execute("ALTER TABLE claims RENAME COLUMN amount_paise TO amount_rupees")


def downgrade():
    op.execute("ALTER TABLE claims ALTER COLUMN amount_rupees TYPE bigint USING (amount_rupees * 100)")
    op.execute("ALTER TABLE claims RENAME COLUMN amount_rupees TO amount_paise")
