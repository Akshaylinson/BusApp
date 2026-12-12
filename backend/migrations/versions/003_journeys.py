"""Recurring commuter preferences, guardian grants and channel-specific journeys."""

from alembic import op

revision = "003_journeys"
down_revision = "002_operations"


def upgrade():
    op.execute("""
    CREATE TABLE regular_journeys (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, account_id uuid NOT NULL
        REFERENCES passenger_accounts ON DELETE CASCADE, service_id uuid NOT NULL, route_id uuid NOT NULL,
      pickup_id uuid NOT NULL, destination_id uuid NOT NULL, weekdays int NOT NULL CHECK(weekdays BETWEEN 1 AND 127),
      pickup_alert boolean NOT NULL, drop_alert boolean NOT NULL, confirm_required boolean NOT NULL,
      paused boolean NOT NULL DEFAULT false, version int NOT NULL DEFAULT 1,
      FOREIGN KEY(tenant_id,service_id,route_id) REFERENCES services(tenant_id,id,route_id),
      FOREIGN KEY(tenant_id,route_id,pickup_id) REFERENCES route_stops(tenant_id,route_id,id),
      FOREIGN KEY(tenant_id,route_id,destination_id) REFERENCES route_stops(tenant_id,route_id,id),
      UNIQUE(tenant_id,id), UNIQUE(account_id,service_id,pickup_id,destination_id)
    );
    CREATE INDEX regular_matching ON regular_journeys(service_id,pickup_id,destination_id) WHERE NOT paused;
    CREATE TABLE journey_days (
      tenant_id uuid NOT NULL, journey_id uuid NOT NULL, service_date date NOT NULL,
      state text NOT NULL CHECK(state IN ('confirmed','skipped')), trip_id uuid,
      PRIMARY KEY(journey_id,service_date), FOREIGN KEY(tenant_id,journey_id) REFERENCES regular_journeys(tenant_id,id) ON DELETE CASCADE,
      FOREIGN KEY(tenant_id,trip_id) REFERENCES trips(tenant_id,id)
    );
    ALTER TABLE journeys ADD COLUMN purpose text NOT NULL DEFAULT 'dropoff' CHECK(purpose IN ('pickup','dropoff'));
    ALTER TABLE journeys DROP CONSTRAINT journeys_account_id_trip_id_occurrence_id_key;
    ALTER TABLE journeys ADD UNIQUE(account_id,trip_id,occurrence_id,purpose);
    ALTER TABLE outbox ADD COLUMN purpose text NOT NULL DEFAULT 'dropoff';
    UPDATE outbox SET purpose='school' WHERE channel='whatsapp';
    ALTER TABLE outbox DROP CONSTRAINT outbox_event_id_channel_recipient_id_key;
    ALTER TABLE outbox ADD UNIQUE(event_id,channel,recipient_id,purpose);
    ALTER TABLE outbox ADD COLUMN attempts int NOT NULL DEFAULT 0;
    ALTER TABLE outbox ADD COLUMN next_attempt_at timestamptz NOT NULL DEFAULT now();
    ALTER TABLE outbox ADD COLUMN payload jsonb;
    ALTER TABLE outbox ADD COLUMN delivery_status text;
    CREATE TABLE students (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),tenant_id uuid NOT NULL REFERENCES tenants,
      reference text NOT NULL,display_name text NOT NULL, UNIQUE(tenant_id,reference)
    );
    INSERT INTO students(tenant_id,reference,display_name)
      SELECT DISTINCT tenant_id,student_ref,student_ref FROM school_assignments;
    ALTER TABLE school_assignments ADD FOREIGN KEY(tenant_id,student_ref) REFERENCES students(tenant_id,reference);
    CREATE TABLE school_holidays (tenant_id uuid REFERENCES tenants,day date,reason text NOT NULL,PRIMARY KEY(tenant_id,day));
    CREATE TABLE tracking_grants (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, trip_id uuid NOT NULL,
      assignment_id uuid NOT NULL REFERENCES school_assignments ON DELETE CASCADE, token_hash text UNIQUE NOT NULL,
      session_hash text UNIQUE, redeemed_at timestamptz, expires_at timestamptz NOT NULL,
      FOREIGN KEY(tenant_id,trip_id) REFERENCES trips(tenant_id,id)
    );
    CREATE VIEW tracking_keys WITH (security_barrier=true) AS SELECT tenant_id,token_hash,session_hash FROM tracking_grants
      WHERE expires_at>now();
    CREATE TABLE chat_sessions (
      channel text NOT NULL, sender text NOT NULL, state jsonb NOT NULL DEFAULT '{}',
      language text NOT NULL DEFAULT 'en',expires_at timestamptz NOT NULL,PRIMARY KEY(channel,sender)
    );
    CREATE TABLE chat_replies (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),channel text NOT NULL,sender text NOT NULL,message_id text NOT NULL,
      content text NOT NULL,created_at timestamptz DEFAULT now(),status text NOT NULL DEFAULT 'pending',UNIQUE(channel,message_id)
    );
    CREATE TABLE wa_journeys (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),tenant_id uuid NOT NULL,sender text NOT NULL,trip_id uuid NOT NULL,
      route_id uuid NOT NULL,occurrence_id uuid NOT NULL,language text NOT NULL, ended_at timestamptz,
      FOREIGN KEY(tenant_id,trip_id,route_id) REFERENCES trips(tenant_id,id,route_id),
      FOREIGN KEY(tenant_id,route_id,occurrence_id) REFERENCES route_stops(tenant_id,route_id,id),
      UNIQUE(trip_id,sender)
    );
    CREATE TABLE institution_plans (
      tenant_id uuid PRIMARY KEY REFERENCES tenants,plan_name text NOT NULL,vehicle_fee_minor bigint NOT NULL CHECK(vehicle_fee_minor>=0),
      included_units int NOT NULL CHECK(included_units>=0),currency text NOT NULL DEFAULT 'INR',
      period_start date NOT NULL,period_end date NOT NULL CHECK(period_end>=period_start)
    );
    ALTER TABLE staff DROP CONSTRAINT staff_role_check;
    ALTER TABLE staff ADD CHECK(role IN ('admin','driver','platform'));
    ALTER TABLE sessions ADD COLUMN refresh_hash text UNIQUE;
    ALTER TABLE sessions ADD COLUMN refresh_expires_at timestamptz;
    ALTER TABLE routes ADD COLUMN state text NOT NULL DEFAULT 'published' CHECK(state IN ('draft','published','archived'));
    ALTER TABLE routes ADD COLUMN parent_id uuid REFERENCES routes;
    ALTER TABLE vehicles ADD COLUMN archived boolean NOT NULL DEFAULT false;
    ALTER TABLE services ADD COLUMN archived boolean NOT NULL DEFAULT false;
    ALTER TABLE staff ADD COLUMN active boolean NOT NULL DEFAULT true;
    ALTER TABLE guardians ADD COLUMN paused boolean NOT NULL DEFAULT false;
    CREATE OR REPLACE VIEW public_vehicles WITH (security_barrier=true) AS
      SELECT v.tenant_id,v.id,v.public_ref,v.label,t.name AS operator FROM vehicles v JOIN tenants t ON v.tenant_id=t.id
      WHERE t.enabled AND t.sector='PRIVATE_OPERATOR' AND v.public_ref IS NOT NULL AND NOT v.archived;
    GRANT SELECT ON tracking_keys TO transit_app;
    GRANT SELECT,INSERT,UPDATE,DELETE ON chat_sessions,chat_replies TO transit_app;
    GRANT INSERT,UPDATE ON tenants,staff,vehicles,routes,stops,route_stops,services,guardians,school_assignments TO transit_app;
    GRANT DELETE ON school_assignments,route_stops,cancellations TO transit_app;
    GRANT SELECT ON audit_log TO transit_app;
    """)
    for table in (
        "regular_journeys",
        "journey_days",
        "students",
        "school_holidays",
        "tracking_grants",
        "wa_journeys",
        "institution_plans",
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY scoped ON {table} USING (tenant_id=nullif(current_setting('transit.tenant',true),'')::uuid)"
        )
        op.execute(f"GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO transit_app")
    # The security-invoker view applies the caller's RLS context to every source.
    op.execute("""
    CREATE VIEW eligible_recipients WITH (security_invoker=true) AS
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
      AND NOT EXISTS(SELECT 1 FROM school_holidays h WHERE h.day=tr.service_date AND h.tenant_id=tr.tenant_id)
      UNION
      SELECT j.tenant_id,j.trip_id,j.occurrence_id,'whatsapp',j.id,'dropoff' FROM wa_journeys j WHERE j.ended_at IS NULL;
    GRANT SELECT ON eligible_recipients TO transit_app;
    """)


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup to preserve journey history.")
