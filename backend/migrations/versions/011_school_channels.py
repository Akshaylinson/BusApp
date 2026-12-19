"""School delivery selection, guardian pairing and tenant-scoped chat."""

from alembic import op

revision = "011_school_channels"
down_revision = "010_last_match"


def upgrade():
    op.execute("""
    ALTER TABLE tenants ADD notification_channel text DEFAULT 'app' NOT NULL,
      ADD whatsapp_phone_number_id text UNIQUE,
      ADD CHECK (notification_channel='app' OR (sector='SCHOOL' AND notification_channel='whatsapp' AND whatsapp_phone_number_id IS NOT NULL)),
      ADD CHECK (sector='SCHOOL' OR whatsapp_phone_number_id IS NULL);
    CREATE TABLE guardian_devices(
      tenant_id uuid NOT NULL, guardian_id uuid PRIMARY KEY,
      pairing_hash text UNIQUE, pairing_until timestamptz,
      session_hash text UNIQUE, token text, token_hash text UNIQUE,
      FOREIGN KEY(tenant_id,guardian_id) REFERENCES guardians(tenant_id,id) ON DELETE CASCADE);
    ALTER TABLE guardian_devices ENABLE ROW LEVEL SECURITY;
    CREATE POLICY scoped ON guardian_devices USING
      (tenant_id=nullif(current_setting('transit.tenant',true),'')::uuid);
    GRANT SELECT,INSERT,UPDATE,DELETE ON guardian_devices TO transit_app;
    ALTER TABLE whatsapp_receipts DROP CONSTRAINT whatsapp_receipts_channel_check;
    UPDATE chat_replies SET status='cancelled',content='' WHERE channel='school' AND status='pending';
    DELETE FROM chat_inbox WHERE channel='school';
    DELETE FROM chat_sessions WHERE channel='school';
    DO $$
    DECLARE school_id uuid;
    BEGIN
      FOR school_id IN SELECT id FROM tenants WHERE sector='SCHOOL' LOOP
        PERFORM set_config('transit.tenant',school_id::text,true);
        DELETE FROM tracking_grants WHERE tenant_id=school_id;
        UPDATE outbox SET status='cancelled',lease_until=NULL
          WHERE tenant_id=school_id AND purpose='school' AND status IN ('pending','leased');
      END LOOP;
      PERFORM set_config('transit.tenant','',true);
    END $$;
    """)
    for table in ("chat_sessions", "chat_replies", "chat_inbox", "whatsapp_receipts"):
        op.execute(f"""ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY scoped ON {table} USING (channel='public' OR channel=current_setting('transit.tenant',true))""")
    op.execute("""
    CREATE OR REPLACE FUNCTION revoke_guardian_grants() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT NEW.consent THEN NEW.verified=false; END IF;
      IF NOT NEW.verified OR NOT NEW.consent OR NEW.paused THEN
        DELETE FROM guardian_devices WHERE guardian_id=NEW.id;
        UPDATE chat_replies SET status='cancelled',content='' WHERE channel=NEW.tenant_id::text AND sender=NEW.contact AND status='pending';
        DELETE FROM tracking_grants WHERE assignment_id IN
          (SELECT id FROM school_assignments WHERE guardian_id=NEW.id AND tenant_id=NEW.tenant_id);
      END IF;
      RETURN NEW;
    END $$;
    ALTER VIEW eligible_recipients RENAME TO journey_candidates;
    CREATE VIEW eligible_recipients WITH (security_invoker=true) AS
    SELECT j.tenant_id,j.trip_id,j.occurrence_id,
      CASE WHEN j.purpose='school' AND t.notification_channel='app' THEN 'fcm' ELSE j.channel END AS channel,
      j.recipient_id,j.purpose
    FROM journey_candidates j JOIN tenants t ON t.id=j.tenant_id AND t.enabled
    WHERE (j.purpose<>'school' AND t.sector='PRIVATE_OPERATOR') OR
      (j.purpose='school' AND t.sector='SCHOOL' AND (t.notification_channel='whatsapp'
       OR EXISTS(SELECT 1 FROM guardian_devices d WHERE d.guardian_id=j.recipient_id AND d.token IS NOT NULL)));
    GRANT SELECT ON eligible_recipients TO transit_app;
    """)


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup.")
