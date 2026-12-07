from alembic import op
from relay.external_schema import JOBS_V1, DUE_V1

revision = "n003"
down_revision = "n002"
branch_labels = depends_on = None


def upgrade():
    op.execute(JOBS_V1)
    op.execute(DUE_V1)


def downgrade():
    op.drop_table("external_jobs")
