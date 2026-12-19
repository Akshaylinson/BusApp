"""Short-lived, tenant-scoped recovery buffer for Redis stream handoff."""

from alembic import op

revision = "012_gps_processing"
down_revision = "011_school_channels"


def upgrade():
    op.execute("""
    CREATE TABLE gps_pending (
        tenant_id uuid NOT NULL,
        trip_id uuid NOT NULL,
        sequence bigint NOT NULL,
        packet jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (trip_id,sequence),
        FOREIGN KEY (tenant_id,trip_id) REFERENCES trips(tenant_id,id) ON DELETE CASCADE
    );
    CREATE INDEX gps_pending_recovery ON gps_pending(tenant_id,created_at);
    ALTER TABLE gps_pending ENABLE ROW LEVEL SECURITY;
    CREATE POLICY scoped ON gps_pending USING
      (tenant_id=nullif(current_setting('transit.tenant',true),'')::uuid);
    GRANT SELECT,INSERT,DELETE ON gps_pending TO transit_app;
    """)


def downgrade():
    op.execute("DROP TABLE gps_pending")
