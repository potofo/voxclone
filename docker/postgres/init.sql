-- Postgres initialisation for the Qwen3-TTS local dev stack.
-- The base image already creates the qwen3 database/user via env vars; this
-- script only ensures gen_random_uuid() and JSONB indexing are available.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Optional: a separate test database used by integration tests so they do
-- not collide with the developer's working DB.
SELECT 'CREATE DATABASE qwen3_test OWNER qwen3'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'qwen3_test')
\gexec
