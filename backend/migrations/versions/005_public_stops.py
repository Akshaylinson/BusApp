from alembic import op

revision = "005_public_stops"
down_revision = "004_delivery"


def upgrade():
    op.execute("""CREATE POLICY shared_stop_insert ON stops FOR INSERT WITH CHECK
        (tenant_id IS NULL AND current_setting('transit.platform',true)='on')""")


def downgrade():
    op.execute("DROP POLICY shared_stop_insert ON stops")
