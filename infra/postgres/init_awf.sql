-- ==============================================================================
-- Local PostgreSQL 13+ Initialization Script for Agentic_os_2.0
-- Run as superuser (e.g. postgres):
--   psql -U postgres -f infra/postgres/init_awf.sql
-- Replace CHANGE_ME_AWF_PASS and CHANGE_ME_RO_PASS before running!
-- ==============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'awf') THEN
        CREATE ROLE awf WITH LOGIN PASSWORD 'CHANGE_ME_AWF_PASS';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'awf_ro') THEN
        CREATE ROLE awf_ro WITH LOGIN PASSWORD 'CHANGE_ME_RO_PASS';
    END IF;
END
$$;

SELECT 'CREATE DATABASE awf OWNER awf'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'awf')\gexec

\connect awf

-- Ensure read-only role cannot mutate data (for P7 custom read-only MCP server)
ALTER ROLE awf_ro SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE awf TO awf_ro;
GRANT USAGE ON SCHEMA public TO awf_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE awf IN SCHEMA public
    GRANT SELECT ON TABLES TO awf_ro;
