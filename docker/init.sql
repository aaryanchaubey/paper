-- =============================================================================
-- PostgreSQL 16 — database initialisation script
--
-- This file runs ONCE on a fresh container (docker-entrypoint-initdb.d).
-- Tables are created by Alembic migrations, not here.
-- This script handles PostgreSQL-specific extensions and session defaults only.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- Extensions
-- ---------------------------------------------------------------------------

-- UUID generation (useful for unique trade IDs if needed in SQL)
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Trigram index support — fast LIKE / ILIKE queries on symbol names, etc.
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- Better statistics for query planner on JSONB columns
CREATE EXTENSION IF NOT EXISTS "pg_stat_statements";

-- ---------------------------------------------------------------------------
-- Database-level settings
-- ---------------------------------------------------------------------------

-- Store all timestamps in IST (UTC+5:30).
-- Applications should convert to UTC before storage for portability,
-- but this ensures the DB session default matches the deployment region.
ALTER DATABASE algo_trading SET timezone TO 'Asia/Kolkata';

-- Improve JSONB query performance on tables like trades / strategies
ALTER DATABASE algo_trading SET jit TO off;

-- ---------------------------------------------------------------------------
-- Roles (optional — tighten permissions in production)
-- ---------------------------------------------------------------------------

-- Read-only role for reporting / dashboards
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'algo_readonly') THEN
        CREATE ROLE algo_readonly NOLOGIN;
    END IF;
END
$$;

-- Comments for documentation
COMMENT ON DATABASE algo_trading IS 'Algo trading platform — paper + live trading data';
