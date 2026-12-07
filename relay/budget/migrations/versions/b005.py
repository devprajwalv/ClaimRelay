"""Store INR transactions as exact rupee amounts."""
from alembic import op

revision = "b005"
down_revision = "b004"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE budget ALTER COLUMN available_paise TYPE numeric(19,2) USING (available_paise * 0.01)")
    op.execute("ALTER TABLE budget RENAME COLUMN available_paise TO available_rupees")
    op.execute("ALTER TABLE reservations ALTER COLUMN amount_paise TYPE numeric(19,2) USING (amount_paise * 0.01)")
    op.execute("ALTER TABLE reservations RENAME COLUMN amount_paise TO amount_rupees")
    op.execute("ALTER TABLE reservation_parts ALTER COLUMN amount_paise TYPE numeric(19,2) USING (amount_paise * 0.01)")
    op.execute("ALTER TABLE reservation_parts RENAME COLUMN amount_paise TO amount_rupees")


def downgrade():
    op.execute("ALTER TABLE budget ALTER COLUMN available_rupees TYPE bigint USING (available_rupees * 100)")
    op.execute("ALTER TABLE budget RENAME COLUMN available_rupees TO available_paise")
    op.execute("ALTER TABLE reservations ALTER COLUMN amount_rupees TYPE bigint USING (amount_rupees * 100)")
    op.execute("ALTER TABLE reservations RENAME COLUMN amount_rupees TO amount_paise")
    op.execute("ALTER TABLE reservation_parts ALTER COLUMN amount_rupees TYPE bigint USING (amount_rupees * 100)")
    op.execute("ALTER TABLE reservation_parts RENAME COLUMN amount_rupees TO amount_paise")
