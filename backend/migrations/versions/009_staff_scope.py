"""Constrain staff and session rows to their tenant, including during sign-in."""

from alembic import op

revision = "009_staff_scope"
down_revision = "008_service_dates"


def upgrade():
    op.execute("""
    ALTER TABLE staff ENABLE ROW LEVEL SECURITY;
    CREATE POLICY staff_scope ON staff USING(tenant_id=nullif(current_setting('transit.tenant',true),'')::uuid);
    ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
    CREATE POLICY session_scope ON sessions USING(EXISTS(SELECT 1 FROM staff s WHERE s.id=user_id));
    CREATE FUNCTION public.staff_tenant(selector text, credential text) RETURNS uuid
      LANGUAGE sql STABLE STRICT SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT s.tenant_id FROM public.staff s WHERE selector='login' AND s.login=credential
        UNION ALL
        SELECT s.tenant_id FROM public.sessions a JOIN public.staff s ON s.id=a.user_id
        WHERE (selector='access' AND a.secret_hash=credential) OR (selector='refresh' AND a.refresh_hash=credential)
        LIMIT 1
      $$;
    REVOKE ALL ON FUNCTION public.staff_tenant(text,text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION public.staff_tenant(text,text) TO transit_app;
    """)


def downgrade():
    op.execute("""DROP FUNCTION public.staff_tenant(text,text);
        DROP POLICY session_scope ON sessions; ALTER TABLE sessions DISABLE ROW LEVEL SECURITY;
        DROP POLICY staff_scope ON staff; ALTER TABLE staff DISABLE ROW LEVEL SECURITY;""")
