-- Least-privilege PostgreSQL roles isolated per microservice.
-- Run as database owner/superuser AFTER migrations 01..10:
--   psql -X -v ON_ERROR_STOP=1 \
--     -v auth_password="$AUTH_DB_PASSWORD" \
--     -v catalogue_password="$CATALOGUE_DB_PASSWORD" \
--     -v planner_password="$PLANNER_DB_PASSWORD" \
--     -v rag_password="$RAG_DB_PASSWORD" \
--     -U smarttourism -d smarttourism \
--     -f database/service_roles.sql

\if :{?auth_password}
\else
  \echo 'Missing psql variable: auth_password'
  \quit 2
\endif
\if :{?catalogue_password}
\else
  \echo 'Missing psql variable: catalogue_password'
  \quit 2
\endif
\if :{?planner_password}
\else
  \echo 'Missing psql variable: planner_password'
  \quit 2
\endif
\if :{?rag_password}
\else
  \echo 'Missing psql variable: rag_password'
  \quit 2
\endif

BEGIN;

DO $$
DECLARE
    role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['svc_auth', 'svc_catalogue', 'svc_planner_ml', 'svc_ai_rag'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
            EXECUTE format(
                'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION',
                role_name
            );
        END IF;
    END LOOP;
END
$$;

ALTER ROLE svc_auth WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD :'auth_password';
ALTER ROLE svc_catalogue WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD :'catalogue_password';
ALTER ROLE svc_planner_ml WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD :'planner_password';
ALTER ROLE svc_ai_rag WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD :'rag_password';

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON SCHEMA public, rag, app_auth, app_travel, app_feedback
    FROM svc_auth, svc_catalogue, svc_planner_ml, svc_ai_rag;

DO $$
DECLARE
    db_name text := current_database();
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO svc_auth, svc_catalogue, svc_planner_ml, svc_ai_rag', db_name);
END
$$;

-- 1. auth-service: strictly app_auth schema only.
GRANT USAGE ON SCHEMA app_auth TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
    app_auth.app_users,
    app_auth.sessions,
    app_auth.refresh_tokens
TO svc_auth;

-- 2. catalogue-service: read-only on public catalogue & non-nominative official directories.
GRANT USAGE ON SCHEMA public TO svc_catalogue;
GRANT SELECT ON TABLE
    public.regions,
    public.cities,
    public.provinces,
    public.localities,
    public.place_categories,
    public.tourist_places,
    public.activities,
    public.activity_places,
    public.place_category_links,
    public.data_sources,
    public.government_tourism_statistics,
    public.government_hotels,
    public.government_travel_agencies,
    public.government_travel_agencies_xls,
    public.government_tourist_guides_stats
TO svc_catalogue;
GRANT SELECT (id, city, category, working_language, source_file, created_at)
    ON TABLE public.government_tourist_guides
    TO svc_catalogue;

-- 3. planner-ml-service: DML on app_travel & app_feedback + read-only catalogue reference.
GRANT USAGE ON SCHEMA app_travel, app_feedback, public TO svc_planner_ml;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
    app_travel.saved_plans,
    app_feedback.interaction_history,
    app_feedback.validation_feedback
TO svc_planner_ml;
GRANT SELECT ON TABLE
    public.tourist_places,
    public.place_categories
TO svc_planner_ml;

-- 4. ai-rag-service: read-only on rag.semantic_passages and public.tourist_places.
GRANT USAGE ON SCHEMA rag, public TO svc_ai_rag;
GRANT SELECT ON TABLE
    rag.semantic_passages,
    public.tourist_places,
    public.place_categories
TO svc_ai_rag;

COMMIT;
