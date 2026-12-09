-- 001_extensions_and_roles.sql
-- Extensions and database roles for Sabzi Wala (05_DATABASE_ERD.md v1.7)
-- Note: sabziwala_api_role password is passed via session setting 'sabziwala.api_role_password'
-- by backend/migrate.py from .env (API_ROLE_PASSWORD). Never hardcode passwords here.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 1. Runtime API & worker role (LOGIN, NOINHERIT, NOBYPASSRLS)
DO $$
DECLARE
    v_api_pw TEXT := NULLIF(pg_catalog.current_setting('sabziwala.api_role_password', true), '');
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'sabziwala_api_role') THEN
        IF v_api_pw IS NULL THEN
            RAISE EXCEPTION 'Missing API_ROLE_PASSWORD: set sabziwala.api_role_password before creating sabziwala_api_role';
        END IF;
        EXECUTE pg_catalog.format(
            'CREATE ROLE sabziwala_api_role WITH LOGIN NOINHERIT NOBYPASSRLS PASSWORD %L',
            v_api_pw
        );
    ELSIF v_api_pw IS NOT NULL THEN
        EXECUTE pg_catalog.format(
            'ALTER ROLE sabziwala_api_role WITH LOGIN NOINHERIT NOBYPASSRLS PASSWORD %L',
            v_api_pw
        );
    END IF;
END
$$;

-- 2. Dedicated non-login trigger owner role for stock_movements FOR UPDATE serialization
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'sabziwala_stock_lock_owner') THEN
        CREATE ROLE sabziwala_stock_lock_owner NOLOGIN NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;
