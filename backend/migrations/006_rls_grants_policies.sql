-- 006_rls_grants_policies.sql
-- RLS enablement, REVOKEs, GRANTs, and explicit policies for all 37 tables
-- Source of truth: docs/05_DATABASE_ERD.md v1.7 Section 5

-- 1. Enable Row Level Security on all 37 public.* tables
ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.faisalabad_areas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_addresses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_device_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_security_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.platform_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_verification_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_verification_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_opening_hours ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_service_areas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.marketplace_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.global_products ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.global_product_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.global_product_suggestions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.seller_listings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.carts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cart_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_item_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.stock_movements ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_change_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_change_proposal_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_status_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_complaints ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cod_discrepancies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dispute_evidence_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.moderation_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_monitor_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scheduled_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notification_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_audit_logs ENABLE ROW LEVEL SECURITY;

-- 2. Zero Public Data API exposure + default privilege hardening
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, anon, authenticated;

DO $$
BEGIN
    EXECUTE pg_catalog.format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',
        CURRENT_USER
    );
    EXECUTE pg_catalog.format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated',
        CURRENT_USER
    );
    EXECUTE pg_catalog.format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated',
        CURRENT_USER
    );
    EXECUTE pg_catalog.format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated',
        CURRENT_USER
    );
END
$$;

-- 3. Schema usage for sabziwala_api_role
GRANT USAGE ON SCHEMA public TO sabziwala_api_role;

-- 4. Tier 1: Standard Operational (No Hard Delete) — 20 tables
--    Privileges: SELECT, INSERT, UPDATE
DO $$
DECLARE
    v_tbl TEXT;
    v_tables TEXT[] := ARRAY[
        'user_profiles',
        'user_roles',
        'cities',
        'faisalabad_areas',
        'marketplace_categories',
        'seller_profiles',
        'seller_verification_requests',
        'seller_verification_documents',
        'global_products',
        'global_product_suggestions',
        'seller_categories',
        'seller_listings',
        'orders',
        'order_change_proposals',
        'order_change_proposal_items',
        'order_complaints',
        'cod_discrepancies',
        'reviews',
        'scheduled_jobs',
        'notification_outbox'
    ];
BEGIN
    FOREACH v_tbl IN ARRAY v_tables LOOP
        EXECUTE pg_catalog.format('REVOKE ALL ON public.%I FROM sabziwala_api_role', v_tbl);
        EXECUTE pg_catalog.format('GRANT SELECT, INSERT, UPDATE ON public.%I TO sabziwala_api_role', v_tbl);

        EXECUTE pg_catalog.format('DROP POLICY IF EXISTS pol_api_select ON public.%I', v_tbl);
        EXECUTE pg_catalog.format(
            'CREATE POLICY pol_api_select ON public.%I FOR SELECT TO sabziwala_api_role USING (true)',
            v_tbl
        );
        EXECUTE pg_catalog.format('DROP POLICY IF EXISTS pol_api_insert ON public.%I', v_tbl);
        EXECUTE pg_catalog.format(
            'CREATE POLICY pol_api_insert ON public.%I FOR INSERT TO sabziwala_api_role WITH CHECK (true)',
            v_tbl
        );
        EXECUTE pg_catalog.format('DROP POLICY IF EXISTS pol_api_update ON public.%I', v_tbl);
        EXECUTE pg_catalog.format(
            'CREATE POLICY pol_api_update ON public.%I FOR UPDATE TO sabziwala_api_role USING (true) WITH CHECK (true)',
            v_tbl
        );
    END LOOP;
END
$$;

-- 5. Tier 2: Standard Operational (With Delete) — 7 tables
--    Privileges: SELECT, INSERT, UPDATE, DELETE
DO $$
DECLARE
    v_tbl TEXT;
    v_tables TEXT[] := ARRAY[
        'user_addresses',
        'user_device_tokens',
        'seller_opening_hours',
        'seller_service_areas',
        'carts',
        'cart_items',
        'order_monitor_states'
    ];
BEGIN
    FOREACH v_tbl IN ARRAY v_tables LOOP
        EXECUTE pg_catalog.format('REVOKE ALL ON public.%I FROM sabziwala_api_role', v_tbl);
        EXECUTE pg_catalog.format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO sabziwala_api_role', v_tbl);

        EXECUTE pg_catalog.format('DROP POLICY IF EXISTS pol_api_all ON public.%I', v_tbl);
        EXECUTE pg_catalog.format(
            'CREATE POLICY pol_api_all ON public.%I FOR ALL TO sabziwala_api_role USING (true) WITH CHECK (true)',
            v_tbl
        );
    END LOOP;
END
$$;

-- 6. Tier 3: Evidence Append / Remove — dispute_evidence_files
REVOKE ALL ON public.dispute_evidence_files FROM sabziwala_api_role;
GRANT SELECT, INSERT, DELETE ON public.dispute_evidence_files TO sabziwala_api_role;

DROP POLICY IF EXISTS pol_api_select ON public.dispute_evidence_files;
CREATE POLICY pol_api_select ON public.dispute_evidence_files
    FOR SELECT TO sabziwala_api_role USING (true);
DROP POLICY IF EXISTS pol_api_insert ON public.dispute_evidence_files;
CREATE POLICY pol_api_insert ON public.dispute_evidence_files
    FOR INSERT TO sabziwala_api_role WITH CHECK (true);
DROP POLICY IF EXISTS pol_api_delete ON public.dispute_evidence_files;
CREATE POLICY pol_api_delete ON public.dispute_evidence_files
    FOR DELETE TO sabziwala_api_role USING (true);

-- 7. Tier 4: Notification Read-State Only Update — notifications
REVOKE ALL ON public.notifications FROM sabziwala_api_role;
GRANT SELECT, INSERT ON public.notifications TO sabziwala_api_role;
GRANT UPDATE (is_read, read_at) ON public.notifications TO sabziwala_api_role;

DROP POLICY IF EXISTS pol_api_select ON public.notifications;
CREATE POLICY pol_api_select ON public.notifications
    FOR SELECT TO sabziwala_api_role USING (true);
DROP POLICY IF EXISTS pol_api_insert ON public.notifications;
CREATE POLICY pol_api_insert ON public.notifications
    FOR INSERT TO sabziwala_api_role WITH CHECK (true);
DROP POLICY IF EXISTS pol_api_update ON public.notifications;
CREATE POLICY pol_api_update ON public.notifications
    FOR UPDATE TO sabziwala_api_role USING (true) WITH CHECK (true);

-- 8. Tier 5: Snapshot Column-Restricted Update — order_item_snapshots
REVOKE ALL ON public.order_item_snapshots FROM sabziwala_api_role;
GRANT SELECT, INSERT ON public.order_item_snapshots TO sabziwala_api_role;
GRANT UPDATE (active_quantity, active_line_total_pkr, line_status, updated_at)
    ON public.order_item_snapshots TO sabziwala_api_role;

DROP POLICY IF EXISTS pol_api_select ON public.order_item_snapshots;
CREATE POLICY pol_api_select ON public.order_item_snapshots
    FOR SELECT TO sabziwala_api_role USING (true);
DROP POLICY IF EXISTS pol_api_insert ON public.order_item_snapshots;
CREATE POLICY pol_api_insert ON public.order_item_snapshots
    FOR INSERT TO sabziwala_api_role WITH CHECK (true);
DROP POLICY IF EXISTS pol_api_update ON public.order_item_snapshots;
CREATE POLICY pol_api_update ON public.order_item_snapshots
    FOR UPDATE TO sabziwala_api_role USING (true) WITH CHECK (true);

-- 9. Tier 6: Moderation Expiry-Only Update — moderation_actions
REVOKE ALL ON public.moderation_actions FROM sabziwala_api_role;
GRANT SELECT, INSERT ON public.moderation_actions TO sabziwala_api_role;
GRANT UPDATE (is_active, lifted_by, lifted_at)
    ON public.moderation_actions TO sabziwala_api_role;

DROP POLICY IF EXISTS pol_api_select ON public.moderation_actions;
CREATE POLICY pol_api_select ON public.moderation_actions
    FOR SELECT TO sabziwala_api_role USING (true);
DROP POLICY IF EXISTS pol_api_insert ON public.moderation_actions;
CREATE POLICY pol_api_insert ON public.moderation_actions
    FOR INSERT TO sabziwala_api_role WITH CHECK (true);
DROP POLICY IF EXISTS pol_api_update ON public.moderation_actions;
CREATE POLICY pol_api_update ON public.moderation_actions
    FOR UPDATE TO sabziwala_api_role USING (true) WITH CHECK (true);

-- 10. Tier 7: Append-Only Audit / Ledger — 5 tables
DO $$
DECLARE
    v_tbl TEXT;
    v_tables TEXT[] := ARRAY[
        'user_security_events',
        'global_product_versions',
        'stock_movements',
        'order_status_history',
        'admin_audit_logs'
    ];
BEGIN
    FOREACH v_tbl IN ARRAY v_tables LOOP
        EXECUTE pg_catalog.format('REVOKE ALL ON public.%I FROM sabziwala_api_role', v_tbl);
        EXECUTE pg_catalog.format('GRANT SELECT, INSERT ON public.%I TO sabziwala_api_role', v_tbl);

        EXECUTE pg_catalog.format('DROP POLICY IF EXISTS pol_api_select ON public.%I', v_tbl);
        EXECUTE pg_catalog.format(
            'CREATE POLICY pol_api_select ON public.%I FOR SELECT TO sabziwala_api_role USING (true)',
            v_tbl
        );
        EXECUTE pg_catalog.format('DROP POLICY IF EXISTS pol_api_insert ON public.%I', v_tbl);
        EXECUTE pg_catalog.format(
            'CREATE POLICY pol_api_insert ON public.%I FOR INSERT TO sabziwala_api_role WITH CHECK (true)',
            v_tbl
        );
    END LOOP;
END
$$;

-- 11. Tier 8: Singleton Config — platform_settings
REVOKE ALL ON public.platform_settings FROM sabziwala_api_role;
GRANT SELECT, UPDATE ON public.platform_settings TO sabziwala_api_role;

DROP POLICY IF EXISTS pol_api_select ON public.platform_settings;
CREATE POLICY pol_api_select ON public.platform_settings
    FOR SELECT TO sabziwala_api_role USING (true);
DROP POLICY IF EXISTS pol_api_update ON public.platform_settings;
CREATE POLICY pol_api_update ON public.platform_settings
    FOR UPDATE TO sabziwala_api_role USING (true) WITH CHECK (true);
