from alembic import op

revision = "006_progress"
down_revision = "005_public_stops"


def upgrade():
    op.execute("""
    CREATE TABLE route_segments(tenant_id uuid NOT NULL,route_id uuid NOT NULL,idx int NOT NULL,
        line geometry(LineString,4326) NOT NULL,start_m float8 NOT NULL,length_m float8 NOT NULL,
        PRIMARY KEY(route_id,idx),FOREIGN KEY(tenant_id,route_id) REFERENCES routes(tenant_id,id));
    CREATE INDEX segment_progress ON route_segments(route_id,start_m);
    CREATE FUNCTION prepare_segments() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      DELETE FROM route_segments WHERE route_id=NEW.id;
      INSERT INTO route_segments(tenant_id,route_id,idx,line,start_m,length_m)
        SELECT NEW.tenant_id,NEW.id,idx,line,coalesce(sum(len) OVER(ORDER BY idx ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0),len
        FROM (SELECT path[1] idx,geom AS line,ST_Length(geom::geography) len FROM ST_DumpSegments(NEW.shape)) s WHERE len>0;
      RETURN NEW;
    END $$;
    CREATE TRIGGER prepare_route_segments AFTER INSERT OR UPDATE OF shape ON routes FOR EACH ROW EXECUTE FUNCTION prepare_segments();
    UPDATE routes SET shape=shape;
    CREATE TABLE stop_visits(tenant_id uuid NOT NULL,trip_id uuid NOT NULL,route_id uuid NOT NULL,occurrence_id uuid NOT NULL,
      first_seen timestamptz NOT NULL,arrived_at timestamptz,departed_at timestamptz,PRIMARY KEY(trip_id,occurrence_id),
      FOREIGN KEY(tenant_id,trip_id,route_id) REFERENCES trips(tenant_id,id,route_id),
      FOREIGN KEY(tenant_id,route_id,occurrence_id) REFERENCES route_stops(tenant_id,route_id,id));
    CREATE TABLE reconciliations(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),tenant_id uuid REFERENCES tenants NOT NULL,
      reference text NOT NULL,units int NOT NULL CHECK(units>=0),cost_minor bigint NOT NULL CHECK(cost_minor>=0),
      period_start date NOT NULL,period_end date NOT NULL CHECK(period_end>=period_start),created_at timestamptz DEFAULT now(),UNIQUE(tenant_id,reference));
    CREATE TABLE stop_aliases(stop_id uuid REFERENCES stops NOT NULL,alias text NOT NULL,PRIMARY KEY(stop_id,alias));
    GRANT SELECT,INSERT ON stop_aliases TO transit_app;
    ALTER TABLE trips ADD COLUMN final_state text;
    ALTER TABLE institution_plans ADD COLUMN budget_minor bigint CHECK(budget_minor>=0);
    ALTER TABLE stops ADD COLUMN archived boolean NOT NULL DEFAULT false;
    """)
    for table in ("route_segments", "stop_visits", "reconciliations"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY scoped ON {table} USING(tenant_id=nullif(current_setting('transit.tenant',true),'')::uuid)"
        )
        op.execute(f"GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO transit_app")


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup.")
