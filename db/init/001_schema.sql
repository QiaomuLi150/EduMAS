-- Baseline schema; extend via db/migrations as the project grows.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE SCHEMA IF NOT EXISTS edumas AUTHORIZATION CURRENT_USER;
CREATE TABLE IF NOT EXISTS schema_migrations (
  version text PRIMARY KEY,
  applied_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO schema_migrations(version) VALUES ('001_baseline') ON CONFLICT DO NOTHING;
