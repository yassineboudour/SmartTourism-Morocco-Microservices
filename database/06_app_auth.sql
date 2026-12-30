BEGIN;
CREATE SCHEMA IF NOT EXISTS app_auth;
CREATE TABLE IF NOT EXISTS app_auth.app_users (
    id uuid PRIMARY KEY,
    display_name text NOT NULL CHECK (length(display_name) BETWEEN 2 AND 80),
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS app_auth.sessions (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_auth.app_users(id) ON DELETE CASCADE,
    access_hash bytea NOT NULL UNIQUE,
    access_expires_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);
CREATE TABLE IF NOT EXISTS app_auth.refresh_tokens (
    token_hash bytea PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES app_auth.sessions(id) ON DELETE CASCADE,
    used_at timestamptz
);
CREATE INDEX IF NOT EXISTS auth_sessions_user_idx ON app_auth.sessions (user_id);
CREATE INDEX IF NOT EXISTS auth_refresh_session_idx ON app_auth.refresh_tokens (session_id);
COMMIT;
