from alembic import op
from relay.external_schema import JOBS_V1, DUE_V1

revision = "r004"
down_revision = "r003"
branch_labels = depends_on = None


def upgrade():
    op.execute(JOBS_V1)
    op.execute(DUE_V1)
    op.execute("ALTER TABLE refunds DROP CONSTRAINT refunds_outcome_check")
    op.execute("ALTER TABLE refunds ADD CHECK (outcome IN ('pending','succeeded','declined'))")
    op.execute("ALTER TABLE refunds ADD COLUMN payment_intent text, ADD COLUMN provider_refund_id text")


def downgrade():
    op.execute("ALTER TABLE refunds DROP CONSTRAINT refunds_outcome_check")
    op.execute("ALTER TABLE refunds ADD CHECK (outcome IN ('succeeded','declined'))")
    op.execute("ALTER TABLE refunds DROP COLUMN payment_intent, DROP COLUMN provider_refund_id")
    op.drop_table("external_jobs")
