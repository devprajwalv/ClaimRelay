"""Schema revision for claims."""
from alembic import op

revision = "c001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE claims (
        id uuid PRIMARY KEY,
        amount_paise bigint NOT NULL CHECK (amount_paise > 0),
        simulate_decline boolean NOT NULL,
        state text NOT NULL DEFAULT 'submitted',
        failure_reason text,
        created_at timestamptz NOT NULL DEFAULT now()
    )""")


def downgrade():
    op.execute("DROP TABLE claims")
