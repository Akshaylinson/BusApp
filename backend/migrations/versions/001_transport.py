"""Initial tenant-isolated transport and notification schema."""

from alembic import op

revision = "001_transport"
down_revision = None


def upgrade():
    op.execute("""
    CREATE EXTENSION IF NOT EXISTS postgis;
    CREATE TABLE tenants (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text NOT NULL UNIQUE, sector text NOT NULL CHECK (sector IN ('SCHOOL','PRIVATE_OPERATOR')),
        timezone text NOT NULL DEFAULT 'Asia/Kolkata', enabled boolean NOT NULL DEFAULT true
    );
    CREATE TABLE staff (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants,
        login text NOT NULL UNIQUE, password_hash text NOT NULL,
        role text NOT NULL CHECK (role IN ('admin','driver')), UNIQUE(tenant_id,id)
    );
    CREATE TABLE sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL REFERENCES staff,
        secret_hash text UNIQUE NOT NULL, expires_at timestamptz NOT NULL
    );
    CREATE TABLE vehicles (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants,
        label text NOT NULL, public_ref text UNIQUE, UNIQUE(tenant_id,id), UNIQUE(tenant_id,label)
    );
    CREATE TABLE routes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants,
        name text NOT NULL, direction text NOT NULL, version int NOT NULL DEFAULT 1,
        shape geometry(LineString,4326) NOT NULL, UNIQUE(tenant_id,id)
    );
    CREATE TABLE stops (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid REFERENCES tenants,
        name text NOT NULL, name_ml text NOT NULL, locality text NOT NULL,
        point geometry(Point,4326) NOT NULL
    );
    CREATE TABLE route_stops (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
        route_id uuid NOT NULL, stop_id uuid NOT NULL REFERENCES stops, sequence int NOT NULL,
        distance_m float8 NOT NULL CHECK(distance_m >= 0),
        FOREIGN KEY(tenant_id,route_id) REFERENCES routes(tenant_id,id),
        UNIQUE(tenant_id,id), UNIQUE(route_id,sequence), UNIQUE(tenant_id,route_id,id)
    );
    CREATE FUNCTION validate_stop_scope() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM stops s JOIN tenants t ON t.id=NEW.tenant_id
        WHERE s.id=NEW.stop_id AND (s.tenant_id=NEW.tenant_id OR
        (s.tenant_id IS NULL AND t.sector='PRIVATE_OPERATOR'))) THEN
        RAISE EXCEPTION 'Invalid stop scope';
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER check_stop_scope BEFORE INSERT OR UPDATE ON route_stops
    FOR EACH ROW EXECUTE FUNCTION validate_stop_scope();
    CREATE TABLE services (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, route_id uuid NOT NULL,
        vehicle_id uuid NOT NULL, driver_id uuid NOT NULL, departure time NOT NULL,
        weekdays int NOT NULL DEFAULT 127 CHECK(weekdays BETWEEN 1 AND 127),
        FOREIGN KEY(tenant_id,route_id) REFERENCES routes(tenant_id,id),
        FOREIGN KEY(tenant_id,driver_id) REFERENCES staff(tenant_id,id),
        FOREIGN KEY(tenant_id,vehicle_id) REFERENCES vehicles(tenant_id,id),
        UNIQUE(tenant_id,id), UNIQUE(tenant_id,id,route_id)
    );
    CREATE TABLE cancellations (
        tenant_id uuid NOT NULL, service_id uuid NOT NULL, service_date date NOT NULL,
        PRIMARY KEY(service_id,service_date), FOREIGN KEY(tenant_id,service_id) REFERENCES services(tenant_id,id)
    );
    CREATE TABLE trips (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, service_id uuid NOT NULL,
        route_id uuid NOT NULL, vehicle_id uuid NOT NULL, driver_id uuid NOT NULL,
        session_id uuid NOT NULL REFERENCES sessions, service_date date NOT NULL,
        started_at timestamptz NOT NULL DEFAULT now(), ended_at timestamptz,
        sequence bigint NOT NULL DEFAULT -1, recorded_at timestamptz, latitude float8, longitude float8,
        progress_m float8, speed_mps float8, matched boolean NOT NULL DEFAULT false,
        FOREIGN KEY(tenant_id,service_id,route_id) REFERENCES services(tenant_id,id,route_id),
        FOREIGN KEY(tenant_id,vehicle_id) REFERENCES vehicles(tenant_id,id),
        FOREIGN KEY(tenant_id,driver_id) REFERENCES staff(tenant_id,id),
        UNIQUE(tenant_id,id), UNIQUE(tenant_id,id,route_id), UNIQUE(service_id,service_date)
    );
    CREATE UNIQUE INDEX active_vehicle ON trips(vehicle_id) WHERE ended_at IS NULL;
    CREATE UNIQUE INDEX active_driver ON trips(driver_id) WHERE ended_at IS NULL;
    CREATE TABLE passenger_accounts (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), secret_hash text UNIQUE NOT NULL,
        language text NOT NULL DEFAULT 'en'
    );
    CREATE TABLE devices (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), account_id uuid NOT NULL REFERENCES passenger_accounts ON DELETE CASCADE,
        installation_id uuid UNIQUE NOT NULL, token text UNIQUE NOT NULL
    );
    CREATE TABLE journeys (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, route_id uuid NOT NULL,
        trip_id uuid NOT NULL, occurrence_id uuid NOT NULL, account_id uuid NOT NULL REFERENCES passenger_accounts ON DELETE CASCADE,
        expires_at timestamptz, UNIQUE(account_id,trip_id,occurrence_id),
        FOREIGN KEY(tenant_id,trip_id,route_id) REFERENCES trips(tenant_id,id,route_id),
        FOREIGN KEY(tenant_id,route_id,occurrence_id) REFERENCES route_stops(tenant_id,route_id,id)
    );
    CREATE TABLE guardians (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants,
        contact text NOT NULL, verified boolean NOT NULL DEFAULT false, consent boolean NOT NULL DEFAULT false,
        language text NOT NULL DEFAULT 'en', UNIQUE(tenant_id,contact), UNIQUE(tenant_id,id)
    );
    CREATE TABLE school_assignments (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, guardian_id uuid NOT NULL,
        student_ref text NOT NULL, service_id uuid NOT NULL, route_id uuid NOT NULL, occurrence_id uuid NOT NULL,
        FOREIGN KEY(tenant_id,guardian_id) REFERENCES guardians(tenant_id,id),
        FOREIGN KEY(tenant_id,service_id,route_id) REFERENCES services(tenant_id,id,route_id),
        FOREIGN KEY(tenant_id,route_id,occurrence_id) REFERENCES route_stops(tenant_id,route_id,id),
        UNIQUE(guardian_id,student_ref,service_id,occurrence_id)
    );
    CREATE TABLE stop_events (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, trip_id uuid NOT NULL,
        route_id uuid NOT NULL, occurrence_id uuid NOT NULL, eta_seconds int NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY(tenant_id,trip_id,route_id) REFERENCES trips(tenant_id,id,route_id),
        FOREIGN KEY(tenant_id,route_id,occurrence_id) REFERENCES route_stops(tenant_id,route_id,id),
        UNIQUE(trip_id,occurrence_id), UNIQUE(tenant_id,id)
    );
    CREATE TABLE outbox (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, event_id uuid NOT NULL,
        channel text NOT NULL CHECK(channel IN ('fcm','whatsapp')), recipient_id uuid NOT NULL,
        status text NOT NULL DEFAULT 'pending', lease_until timestamptz, expires_at timestamptz NOT NULL,
        accepted_at timestamptz, provider_ref text,
        FOREIGN KEY(tenant_id,event_id) REFERENCES stop_events(tenant_id,id),
        UNIQUE(event_id,channel,recipient_id)
    );
    CREATE INDEX outbox_pending ON outbox(tenant_id,status,lease_until);
    CREATE INDEX eligible_journeys ON journeys(trip_id,occurrence_id);
    CREATE INDEX eligible_school ON school_assignments(service_id,occurrence_id);
    CREATE INDEX route_stop_lookup ON route_stops(stop_id,route_id,sequence);
    CREATE TABLE audit_log (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants,
        actor_id uuid, action text NOT NULL, resource_id uuid NOT NULL, created_at timestamptz DEFAULT now()
    );
    """)
    for table in (
        "vehicles",
        "routes",
        "stops",
        "route_stops",
        "services",
        "cancellations",
        "trips",
        "journeys",
        "guardians",
        "school_assignments",
        "stop_events",
        "outbox",
        "audit_log",
    ):
        scope = "tenant_id = nullif(current_setting('transit.tenant',true),'')::uuid"
        read = f"({scope} OR tenant_id IS NULL)" if table == "stops" else scope
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY scoped ON {table} USING ({read}) WITH CHECK ({scope})"
        )
    op.execute("""
    CREATE VIEW public_vehicles WITH (security_barrier=true) AS
      SELECT v.tenant_id,v.id,v.public_ref,v.label,t.name AS operator
      FROM vehicles v JOIN tenants t ON v.tenant_id=t.id
      WHERE t.enabled AND t.sector='PRIVATE_OPERATOR' AND v.public_ref IS NOT NULL;
    CREATE VIEW public_active_trips WITH (security_barrier=true) AS
      SELECT tr.id,tr.tenant_id,v.public_ref FROM trips tr
      JOIN public_vehicles v ON tr.vehicle_id=v.id WHERE tr.ended_at IS NULL;
    GRANT USAGE ON SCHEMA public TO transit_app;
    GRANT SELECT ON tenants,staff,public_vehicles,public_active_trips,alembic_version TO transit_app;
    GRANT SELECT,INSERT,UPDATE,DELETE ON sessions TO transit_app;
    GRANT SELECT,INSERT,UPDATE,DELETE ON devices,passenger_accounts,journeys TO transit_app;
    GRANT SELECT ON vehicles,routes,stops,route_stops,services,cancellations,guardians,school_assignments TO transit_app;
    GRANT SELECT,INSERT,UPDATE ON trips,stop_events,outbox TO transit_app;
    GRANT UPDATE(verified,consent) ON guardians TO transit_app;
    GRANT INSERT ON audit_log TO transit_app;
    GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO transit_app;
    """)


def downgrade():
    raise RuntimeError(
        "Restore a pre-migration backup to roll back this initial schema."
    )
