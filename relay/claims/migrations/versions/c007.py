from alembic import op

revision = "c007"
down_revision = "c006"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE claims ADD COLUMN payment_intent text UNIQUE")


def downgrade():
    op.execute("ALTER TABLE claims DROP COLUMN payment_intent")
