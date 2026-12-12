"""Keep the time of the last route match across short GPS detours."""

from alembic import op

revision = "010_last_match"
down_revision = "009_staff_scope"


def upgrade():
    op.execute("""ALTER TABLE trips ADD COLUMN last_matched_at timestamptz;
        UPDATE trips SET last_matched_at=recorded_at WHERE progress_m IS NOT NULL AND ended_at IS NULL""")


def downgrade():
    op.execute("ALTER TABLE trips DROP COLUMN last_matched_at")
