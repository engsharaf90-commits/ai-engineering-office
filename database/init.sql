-- Runs once when the PostgreSQL container is first created.
-- The schema itself is managed by Alembic (backend/migrations); this only enables pgvector.
CREATE EXTENSION IF NOT EXISTS vector;
