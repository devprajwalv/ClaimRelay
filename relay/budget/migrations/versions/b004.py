"""Spread the existing allowance over sixteen balance rows without creating funds."""
from alembic import op

revision = "b004"
down_revision = "b003"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE budget DROP CONSTRAINT budget_id_check")
    op.execute("ALTER TABLE budget ADD CHECK (id BETWEEN 1 AND 16)")
    op.execute("""WITH original AS (SELECT available_paise AS n FROM budget WHERE id=1)
        INSERT INTO budget (id,available_paise)
        SELECT id, n/16 + (id <= n%16)::int FROM original, generate_series(1,16) id
        ON CONFLICT (id) DO UPDATE SET available_paise=excluded.available_paise""")
    op.execute("""CREATE TABLE reservation_parts (
        claim_id uuid REFERENCES reservations(claim_id), bucket integer REFERENCES budget(id),
        amount_paise bigint NOT NULL CHECK (amount_paise>0), PRIMARY KEY(claim_id,bucket)
    )""")
    # Outstanding legacy holds are already excluded from the available balance.
    op.execute("""INSERT INTO reservation_parts
        SELECT claim_id,1,amount_paise FROM reservations WHERE status='held'""")


def downgrade():
    op.drop_table("reservation_parts")
    op.execute("UPDATE budget SET available_paise=(SELECT sum(available_paise) FROM budget) WHERE id=1")
    op.execute("DELETE FROM budget WHERE id<>1")
    op.execute("ALTER TABLE budget DROP CONSTRAINT budget_id_check")
    op.execute("ALTER TABLE budget ADD CHECK (id=1)")
