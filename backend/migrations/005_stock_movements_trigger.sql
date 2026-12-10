-- 005_stock_movements_trigger.sql
-- stock_movements reversal validation trigger + sabziwala_stock_lock_owner hardening
-- Source of truth: docs/05_DATABASE_ERD.md v1.7 Section 4 #24 & Section 5 Item 3

CREATE OR REPLACE FUNCTION public.fn_validate_stock_movement_reversal()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    v_target RECORD;
BEGIN
    IF NEW.movement_type NOT IN ('RESTORE', 'RESTORE_ADJUST') THEN
        RETURN NEW;
    END IF;

    IF NEW.reversed_movement_id IS NULL THEN
        RAISE EXCEPTION 'Reversal movement % requires reversed_movement_id', NEW.movement_type
            USING ERRCODE = 'check_violation';
    END IF;

    -- Lock the referenced reservation row as sabziwala_stock_lock_owner so concurrent reversals serialize
    SELECT id, order_id, listing_id, seller_id,
           movement_type, operation_id, quantity_delta
    INTO v_target
    FROM public.stock_movements
    WHERE id = NEW.reversed_movement_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Referenced stock_movement % does not exist', NEW.reversed_movement_id
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    -- Defensive party match alongside composite FK
    IF v_target.order_id <> NEW.order_id
       OR v_target.listing_id <> NEW.listing_id
       OR v_target.seller_id <> NEW.seller_id THEN
        RAISE EXCEPTION 'Reversal order/listing/seller mismatch for target %', v_target.id
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    -- Rule 1 & Rule 2: Strict 1-to-1 movement_type pairing
    IF NEW.movement_type = 'RESTORE' AND v_target.movement_type <> 'RESERVE' THEN
        RAISE EXCEPTION 'RESTORE may reverse only RESERVE (target % has type %)',
            v_target.id, v_target.movement_type
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.movement_type = 'RESTORE_ADJUST' AND v_target.movement_type <> 'RESERVE_ADJUST' THEN
        RAISE EXCEPTION 'RESTORE_ADJUST may reverse only RESERVE_ADJUST (target % has type %)',
            v_target.id, v_target.movement_type
            USING ERRCODE = 'check_violation';
    END IF;

    -- Rule 3: Exact adjustment operation_id matching
    IF NEW.movement_type = 'RESTORE_ADJUST'
       AND NEW.operation_id IS DISTINCT FROM v_target.operation_id THEN
        RAISE EXCEPTION 'RESTORE_ADJUST operation_id (%) must match target RESERVE_ADJUST operation_id (%)',
            NEW.operation_id, v_target.operation_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Rule 4: Exact quantity match
    IF NEW.quantity_delta <> pg_catalog.abs(v_target.quantity_delta) THEN
        RAISE EXCEPTION 'Reversal quantity % does not match ABS(%) for target %',
            NEW.quantity_delta, v_target.quantity_delta, v_target.id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Rule 5: Validate target has not already been reversed under the FOR UPDATE lock
    IF EXISTS (
        SELECT 1
        FROM public.stock_movements r
        WHERE r.reversed_movement_id = v_target.id
    ) THEN
        RAISE EXCEPTION 'Target reservation movement % has already been reversed', v_target.id
            USING ERRCODE = 'unique_violation';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_stock_movements_validate_reversal ON public.stock_movements;
CREATE TRIGGER trg_stock_movements_validate_reversal
BEFORE INSERT ON public.stock_movements
FOR EACH ROW
WHEN (NEW.movement_type IN ('RESTORE', 'RESTORE_ADJUST'))
EXECUTE FUNCTION public.fn_validate_stock_movement_reversal();

-- Dedicated non-login trigger owner role hardening (Section 5 Item 3)
REVOKE ALL ON SCHEMA public FROM sabziwala_stock_lock_owner;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM sabziwala_stock_lock_owner;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM sabziwala_stock_lock_owner;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM sabziwala_stock_lock_owner;

DO $$
BEGIN
    ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
    ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
    ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;
    ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated;
EXCEPTION
    WHEN SQLSTATE '42501' THEN
        RAISE NOTICE 'Skipping ALTER DEFAULT PRIVILEGES FOR ROLE sabziwala_stock_lock_owner (42501 insufficient_privilege on managed Postgres): %', SQLERRM;
END
$$;

-- Narrowest runtime privileges required strictly for SELECT ... FOR UPDATE on public.stock_movements under RLS
GRANT USAGE ON SCHEMA public TO sabziwala_stock_lock_owner;
GRANT SELECT, UPDATE ON public.stock_movements TO sabziwala_stock_lock_owner;

DROP POLICY IF EXISTS pol_stock_movements_lock_owner_select ON public.stock_movements;
CREATE POLICY pol_stock_movements_lock_owner_select
    ON public.stock_movements FOR SELECT TO sabziwala_stock_lock_owner
    USING (true);

DROP POLICY IF EXISTS pol_stock_movements_lock_owner_update ON public.stock_movements;
CREATE POLICY pol_stock_movements_lock_owner_update
    ON public.stock_movements FOR UPDATE TO sabziwala_stock_lock_owner
    USING (true) WITH CHECK (true);

-- Ownership transfer without inheriting sabziwala_stock_lock_owner table privileges
DO $$
DECLARE
    v_preexisting_member BOOLEAN;
BEGIN
    v_preexisting_member := pg_catalog.pg_has_role(CURRENT_USER, 'sabziwala_stock_lock_owner', 'MEMBER');
    IF v_preexisting_member THEN
        RAISE EXCEPTION 'Migration precondition failed: role % already holds pre-existing membership in sabziwala_stock_lock_owner', CURRENT_USER;
    END IF;

    IF pg_catalog.current_setting('server_version_num')::int >= 160000 THEN
        EXECUTE pg_catalog.format(
            'GRANT sabziwala_stock_lock_owner TO %I WITH INHERIT FALSE',
            CURRENT_USER
        );
        GRANT USAGE, CREATE ON SCHEMA public TO sabziwala_stock_lock_owner;
        ALTER FUNCTION public.fn_validate_stock_movement_reversal()
            OWNER TO sabziwala_stock_lock_owner;
        REVOKE CREATE ON SCHEMA public FROM sabziwala_stock_lock_owner;
    ELSE
        EXECUTE pg_catalog.format(
            'GRANT sabziwala_stock_lock_owner TO %I',
            CURRENT_USER
        );
        GRANT USAGE, CREATE ON SCHEMA public TO sabziwala_stock_lock_owner;
        ALTER FUNCTION public.fn_validate_stock_movement_reversal()
            OWNER TO sabziwala_stock_lock_owner;
        REVOKE CREATE ON SCHEMA public FROM sabziwala_stock_lock_owner;
        EXECUTE pg_catalog.format(
            'REVOKE sabziwala_stock_lock_owner FROM %I',
            CURRENT_USER
        );
    END IF;
END
$$;

REVOKE ALL ON FUNCTION public.fn_validate_stock_movement_reversal()
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fn_validate_stock_movement_reversal()
    TO sabziwala_api_role;
