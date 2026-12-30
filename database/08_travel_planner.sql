BEGIN;
CREATE SCHEMA IF NOT EXISTS app_travel;
CREATE TABLE IF NOT EXISTS app_travel.saved_plans (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_auth.app_users(id) ON DELETE CASCADE,
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    request jsonb NOT NULL,
    plan jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS saved_plans_user_updated_idx
    ON app_travel.saved_plans (user_id, updated_at DESC);
COMMIT;
