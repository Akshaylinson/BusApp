"""Tenant administration and durable, channel-scoped WhatsApp receipt metadata."""

from alembic import op

revision = "002_operations"
down_revision = "001_transport"


def upgrade():
    op.execute("""
    GRANT INSERT ON vehicles,services,cancellations TO transit_app;
    CREATE TABLE whatsapp_receipts (
        channel text NOT NULL CHECK(channel IN ('school','public')), provider_id text NOT NULL,
        kind text NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(channel,provider_id,kind)
    );
    GRANT INSERT,SELECT,DELETE ON whatsapp_receipts TO transit_app;
    CREATE INDEX whatsapp_retention ON whatsapp_receipts(received_at);
    """)


def downgrade():
    op.execute("DROP TABLE whatsapp_receipts")
    op.execute("REVOKE INSERT ON vehicles,services,cancellations FROM transit_app")
