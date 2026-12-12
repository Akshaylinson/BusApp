from alembic import op

revision = "004_delivery"
down_revision = "003_journeys"


def upgrade():
    op.execute("""
    ALTER TABLE devices ADD COLUMN token_hash text UNIQUE;
    ALTER TABLE devices ADD COLUMN updated_at timestamptz DEFAULT now();
    ALTER TABLE chat_replies ADD COLUMN attempts int NOT NULL DEFAULT 0;
    ALTER TABLE chat_replies ADD COLUMN next_attempt_at timestamptz NOT NULL DEFAULT now();
    CREATE INDEX chat_pending ON chat_replies(next_attempt_at) WHERE status='pending';
    CREATE INDEX outbox_provider_ref ON outbox(provider_ref) WHERE provider_ref IS NOT NULL;
    """)


def downgrade():
    op.execute(
        "DROP INDEX outbox_provider_ref; DROP INDEX chat_pending; ALTER TABLE chat_replies DROP COLUMN attempts,DROP COLUMN next_attempt_at; ALTER TABLE devices DROP COLUMN token_hash,DROP COLUMN updated_at"
    )
