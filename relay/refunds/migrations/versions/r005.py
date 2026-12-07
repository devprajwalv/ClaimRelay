"""Store INR transactions as exact rupee amounts."""
from alembic import op

revision = "r005"
down_revision = "r004"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE refunds ALTER COLUMN amount_paise TYPE numeric(19,2) USING (amount_paise * 0.01)")
    op.execute("ALTER TABLE refunds RENAME COLUMN amount_paise TO amount_rupees")


def downgrade():
    op.execute("ALTER TABLE refunds ALTER COLUMN amount_rupees TYPE bigint USING (amount_rupees * 100)")
    op.execute("ALTER TABLE refunds RENAME COLUMN amount_rupees TO amount_paise")
