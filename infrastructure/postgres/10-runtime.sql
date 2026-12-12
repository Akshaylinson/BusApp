-- Local Compose cluster only. The API never receives the database owner credential.
CREATE ROLE transit_app LOGIN PASSWORD 'local-runtime' NOSUPERUSER NOBYPASSRLS;
