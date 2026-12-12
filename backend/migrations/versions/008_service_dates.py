"""Date-bounded assignments and permanent invalidation of revoked school links."""

from alembic import op

revision = "008_service_dates"
down_revision = "007_inbox"


def upgrade():
    for table in ("services", "school_assignments"):
        op.execute(f"""ALTER TABLE {table} ADD COLUMN valid_from date, ADD COLUMN valid_until date,
            ADD CHECK (valid_from IS NULL OR valid_until IS NULL OR valid_until>=valid_from)""")
    op.execute("""CREATE FUNCTION revoke_guardian_grants() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT NEW.consent THEN NEW.verified=false; END IF;
            IF NOT NEW.verified OR NOT NEW.consent OR NEW.paused THEN
                UPDATE chat_replies SET status='cancelled',content='' WHERE channel='school' AND sender=NEW.contact AND status='pending';
                DELETE FROM tracking_grants WHERE assignment_id IN
                    (SELECT id FROM school_assignments WHERE guardian_id=NEW.id AND tenant_id=NEW.tenant_id);
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER revoke_guardian_links BEFORE UPDATE OF verified,consent,paused ON guardians
        FOR EACH ROW EXECUTE FUNCTION revoke_guardian_grants();
    """)
    op.execute("""
    CREATE OR REPLACE VIEW eligible_recipients WITH (security_invoker=true) AS
      SELECT j.tenant_id,j.trip_id,j.occurrence_id,'fcm'::text channel,d.id recipient_id,j.purpose
      FROM journeys j JOIN devices d ON d.account_id=j.account_id WHERE j.expires_at IS NULL
      UNION
      SELECT j.tenant_id,tr.id,v.occ,'fcm',d.id,v.purpose FROM regular_journeys j
      JOIN trips tr ON tr.service_id=j.service_id AND tr.ended_at IS NULL JOIN devices d ON d.account_id=j.account_id
      LEFT JOIN journey_days day ON day.journey_id=j.id AND day.service_date=tr.service_date
      CROSS JOIN LATERAL (VALUES(j.pickup_id,'pickup',j.pickup_alert),
          (j.destination_id,'dropoff',j.drop_alert AND (NOT j.confirm_required OR (day.state='confirmed' AND day.trip_id=tr.id)))) v(occ,purpose,enabled)
      WHERE NOT j.paused AND j.weekdays & (1<<(extract(isodow FROM tr.service_date)::int-1))<>0
      AND day.state IS DISTINCT FROM 'skipped' AND v.enabled
      UNION
      SELECT a.tenant_id,tr.id,a.occurrence_id,'whatsapp',g.id,'school' FROM school_assignments a
      JOIN trips tr ON tr.service_id=a.service_id AND tr.ended_at IS NULL JOIN guardians g ON a.guardian_id=g.id
      WHERE g.verified AND g.consent AND NOT g.paused
      AND (a.valid_from IS NULL OR tr.service_date>=a.valid_from)
      AND (a.valid_until IS NULL OR tr.service_date<=a.valid_until)
      AND NOT EXISTS(SELECT 1 FROM school_holidays h WHERE h.day=tr.service_date AND h.tenant_id=tr.tenant_id)
      UNION
      SELECT j.tenant_id,j.trip_id,j.occurrence_id,'whatsapp',j.id,'dropoff' FROM wa_journeys j WHERE j.ended_at IS NULL;
    """)


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup.")
