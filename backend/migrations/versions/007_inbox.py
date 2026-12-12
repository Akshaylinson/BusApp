from alembic import op

revision = "007_inbox"
down_revision = "006_progress"


def upgrade():
    op.execute("""
    CREATE TABLE chat_inbox(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,channel text NOT NULL,sender text NOT NULL,
        message_id text NOT NULL,command text NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),UNIQUE(channel,message_id));
    CREATE INDEX inbox_order ON chat_inbox(channel,sender,id);
    GRANT SELECT,INSERT,DELETE,UPDATE ON chat_inbox TO transit_app;
    GRANT USAGE ON SEQUENCE chat_inbox_id_seq TO transit_app;
    ALTER TABLE stop_aliases ENABLE ROW LEVEL SECURITY;
    CREATE POLICY public_aliases ON stop_aliases USING (EXISTS(SELECT 1 FROM stops s WHERE s.id=stop_id))
    WITH CHECK(EXISTS(SELECT 1 FROM stops s WHERE s.id=stop_id AND (s.tenant_id=nullif(current_setting('transit.tenant',true),'')::uuid OR
        (s.tenant_id IS NULL AND current_setting('transit.platform',true)='on'))));
    """)


def downgrade():
    op.execute(
        "DROP TABLE chat_inbox; DROP POLICY public_aliases ON stop_aliases; ALTER TABLE stop_aliases DISABLE ROW LEVEL SECURITY"
    )
