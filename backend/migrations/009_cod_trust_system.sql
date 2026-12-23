-- =============================================================================
-- Migration 009: Smart COD Trust & Strike System (Milestone 2)
-- =============================================================================
-- Adds 7 configurable COD trust / strike-tier columns to `public.platform_settings`
-- with CHECK constraints (including cross-column `cod_auto_restrict_strikes >=
-- cod_pickup_only_strikes`), plus a composite index on `public.orders` for
-- fast rolling 30-day verified refusal and completed order lookups.
--
-- Idempotent & preserves existing table-level `sabziwala_api_role` grants
-- (`SELECT, UPDATE` on `platform_settings`; `SELECT, INSERT, UPDATE` on `orders`).
-- =============================================================================

ALTER TABLE public.platform_settings
    ADD COLUMN IF NOT EXISTS cod_new_user_cap_pkr NUMERIC(10,2) NOT NULL DEFAULT 2000.00
        CONSTRAINT chk_platform_settings_cod_new_user_cap CHECK (cod_new_user_cap_pkr > 0),
    ADD COLUMN IF NOT EXISTS cod_trusted_cap_pkr NUMERIC(10,2) NOT NULL DEFAULT 10000.00
        CONSTRAINT chk_platform_settings_cod_trusted_cap CHECK (cod_trusted_cap_pkr > 0),
    ADD COLUMN IF NOT EXISTS cod_watchlist_cap_pkr NUMERIC(10,2) NOT NULL DEFAULT 1500.00
        CONSTRAINT chk_platform_settings_cod_watchlist_cap CHECK (cod_watchlist_cap_pkr > 0),
    ADD COLUMN IF NOT EXISTS cod_trusted_min_orders INTEGER NOT NULL DEFAULT 2
        CONSTRAINT chk_platform_settings_cod_trusted_min_orders CHECK (cod_trusted_min_orders >= 1),
    ADD COLUMN IF NOT EXISTS cod_pickup_only_strikes INTEGER NOT NULL DEFAULT 2
        CONSTRAINT chk_platform_settings_cod_pickup_only_strikes CHECK (cod_pickup_only_strikes >= 1),
    ADD COLUMN IF NOT EXISTS cod_auto_restrict_strikes INTEGER NOT NULL DEFAULT 3
        CONSTRAINT chk_platform_settings_cod_auto_restrict_strikes CHECK (cod_auto_restrict_strikes >= 1),
    ADD COLUMN IF NOT EXISTS cod_auto_restrict_days INTEGER NOT NULL DEFAULT 7
        CONSTRAINT chk_platform_settings_cod_auto_restrict_days CHECK (cod_auto_restrict_days BETWEEN 1 AND 14);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_platform_settings_cod_strikes_order'
          AND conrelid = 'public.platform_settings'::regclass
    ) THEN
        ALTER TABLE public.platform_settings
            ADD CONSTRAINT chk_platform_settings_cod_strikes_order
            CHECK (cod_auto_restrict_strikes >= cod_pickup_only_strikes);
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS ix_orders_customer_cod_trust
    ON public.orders (customer_id, order_status, failed_handover_admin_status, failed_handover_at);
