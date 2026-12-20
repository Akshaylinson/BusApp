"""Allow each school to assign stable references to its imported stops."""

from alembic import op

revision = "013_stop_references"
down_revision = "012_gps_processing"


def upgrade():
    op.execute("""
        ALTER TABLE stops ADD COLUMN reference varchar(64),
        ADD CONSTRAINT stop_reference_per_tenant UNIQUE (tenant_id,reference)
    """)


def downgrade():
    op.execute("ALTER TABLE stops DROP COLUMN reference")
