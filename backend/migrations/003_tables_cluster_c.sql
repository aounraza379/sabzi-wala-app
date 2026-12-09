-- 003_tables_cluster_c.sql
-- Tables 20-27: Cluster C (Cart, Orders + State Matrix CHECK, Snapshots, Stock Ledger, Proposals, History)
-- Source of truth: docs/05_DATABASE_ERD.md v1.7 Sections 3 & 4

-- 20. carts
CREATE TABLE IF NOT EXISTS public.carts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL UNIQUE REFERENCES public.user_profiles(id),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    fulfilment_type TEXT NULL
        CONSTRAINT chk_carts_fulfilment CHECK (fulfilment_type IS NULL OR fulfilment_type IN ('DELIVERY', 'PICKUP')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_carts_id_seller UNIQUE (id, seller_id)
);

-- 21. cart_items
CREATE TABLE IF NOT EXISTS public.cart_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cart_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    listing_id UUID NOT NULL,
    quantity NUMERIC(10,3) NOT NULL
        CONSTRAINT chk_cart_items_qty CHECK (quantity > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_cart_items_cart_seller
        FOREIGN KEY (cart_id, seller_id) REFERENCES public.carts(id, seller_id) ON DELETE CASCADE,
    CONSTRAINT fk_cart_items_listing_seller
        FOREIGN KEY (listing_id, seller_id) REFERENCES public.seller_listings(id, seller_id),
    CONSTRAINT uq_cart_items_cart_listing UNIQUE (cart_id, listing_id)
);

-- 22. orders
CREATE TABLE IF NOT EXISTS public.orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_number TEXT NOT NULL UNIQUE,
    customer_id UUID NOT NULL REFERENCES public.user_profiles(id),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    city_id UUID NOT NULL REFERENCES public.cities(id),
    idempotency_key TEXT NOT NULL,

    -- Independent State Dimensions (OP-08)
    order_status TEXT NOT NULL DEFAULT 'PLACED'
        CONSTRAINT chk_orders_order_status CHECK (
            order_status IN (
                'PLACED',
                'AWAITING_CUSTOMER_ITEM_APPROVAL',
                'ACCEPTED',
                'MODIFICATION_REQUESTED',
                'PREPARING',
                'PREP_CANCEL_REQUESTED',
                'ADMIN_ESCALATED',
                'READY_FOR_PICKUP',
                'OUT_FOR_DELIVERY',
                'DISPATCH_INTERCEPT_REQUESTED',
                'DELIVERED_PENDING_CONFIRM',
                'COMPLETED',
                'REJECTED',
                'EXPIRED_NO_RESPONSE',
                'CANCELLED',
                'FAILED_HANDOVER'
            )
        ),
    payment_status TEXT NOT NULL DEFAULT 'COD_PENDING'
        CONSTRAINT chk_orders_payment_status CHECK (
            payment_status IN (
                'COD_PENDING',
                'COD_COLLECTED',
                'DISCREPANCY_REPORTED',
                'UNDER_ADMIN_INVESTIGATION',
                'RESOLVED_ADJUSTED',
                'RESOLVED_CONFIRMED',
                'NOT_APPLICABLE_CANCELLED'
            )
        ),
    delivery_status TEXT NOT NULL DEFAULT 'NOT_STARTED'
        CONSTRAINT chk_orders_delivery_status CHECK (
            delivery_status IN (
                'NOT_STARTED',
                'AWAITING_PICKUP',
                'DISPATCHED_BY_SELLER',
                'MISSED_SLOT_REVISED_ETA',
                'HANDED_OVER',
                'NOT_FULFILLED_CANCELLED',
                'FAILED_ATTEMPT'
            )
        ),

    -- Fulfilment & Scheduling
    fulfilment_type TEXT NOT NULL
        CONSTRAINT chk_orders_fulfilment_type CHECK (fulfilment_type IN ('DELIVERY', 'PICKUP')),
    schedule_type TEXT NOT NULL
        CONSTRAINT chk_orders_schedule_type CHECK (schedule_type IN ('IMMEDIATE', 'SCHEDULED')),
    scheduled_slot_start TIMESTAMPTZ NULL,
    scheduled_slot_end TIMESTAMPTZ NULL,
    promised_eta_at TIMESTAMPTZ NULL,
    revised_eta_at TIMESTAMPTZ NULL,
    missed_slot_flag_count SMALLINT NOT NULL DEFAULT 0
        CONSTRAINT chk_orders_missed_slot_count CHECK (missed_slot_flag_count BETWEEN 0 AND 2),

    -- Exception Origin & Cancel Guards
    unavailable_pref TEXT NOT NULL DEFAULT 'ASK_ME_FIRST'
        CONSTRAINT chk_orders_unavailable_pref CHECK (
            unavailable_pref IN ('ASK_ME_FIRST', 'REMOVE_AND_DELIVER_REST', 'CANCEL_ENTIRE_ORDER')
        ),
    unavailable_origin_state TEXT NULL
        CONSTRAINT chk_orders_unavailable_origin CHECK (
            unavailable_origin_state IS NULL OR unavailable_origin_state IN ('PLACED', 'ACCEPTED', 'PREPARING')
        ),
    prep_cancel_origin_state TEXT NULL
        CONSTRAINT chk_orders_prep_cancel_origin CHECK (
            prep_cancel_origin_state IS NULL OR prep_cancel_origin_state IN ('PREPARING', 'READY_FOR_PICKUP')
        ),
    prep_cancel_used BOOLEAN NOT NULL DEFAULT FALSE,
    cancellation_actor TEXT NULL
        CONSTRAINT chk_orders_cancellation_actor CHECK (
            cancellation_actor IS NULL OR cancellation_actor IN ('CUSTOMER', 'SELLER', 'ADMIN', 'SYSTEM')
        ),
    cancellation_reason_code TEXT NULL
        CONSTRAINT chk_orders_cancellation_reason_code CHECK (
            cancellation_reason_code IS NULL OR cancellation_reason_code IN (
                'CUS_CHANGED_MIND_PRE_PREP',
                'CUS_PREP_CANCEL_APPROVED',
                'CUS_PREP_CANCEL_TIMEOUT',
                'CUS_DISPATCH_INTERCEPTED',
                'CUS_REJECTED_UNAVAILABLE_CHANGE',
                'CUS_NO_RESPONSE_UNAVAILABLE_TIMEOUT',
                'CUS_MISSED_DELIVERY_SLOT',
                'SEL_OUT_OF_STOCK',
                'SEL_SHOP_CLOSED_UNAVAILABLE',
                'SEL_DELIVERY_UNABLE',
                'SEL_EMERGENCY_CANCEL',
                'SYS_SELLER_RESPONSE_TIMEOUT',
                'ADM_DISPUTE_OR_MODERATION_CANCEL'
            )
        ),
    cancellation_note TEXT NULL,

    -- Contact & Delivery Snapshot
    customer_contact_phone TEXT NULL,
    delivery_area_id UUID NULL REFERENCES public.faisalabad_areas(id),
    delivery_address_snapshot JSONB NULL,
    pickup_code TEXT NULL,

    -- COD Financials
    items_subtotal_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_orders_subtotal CHECK (items_subtotal_pkr >= 0),
    delivery_fee_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_orders_delivery_fee CHECK (delivery_fee_pkr >= 0),
    platform_fee_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00
        CONSTRAINT chk_orders_platform_fee CHECK (platform_fee_pkr >= 0),
    commission_rate_bps INT NOT NULL DEFAULT 0
        CONSTRAINT chk_orders_commission_bps CHECK (commission_rate_bps BETWEEN 0 AND 10000),
    commission_amount_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00
        CONSTRAINT chk_orders_commission_amt CHECK (commission_amount_pkr >= 0),
    total_cod_due_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_orders_total_cod CHECK (
            total_cod_due_pkr = items_subtotal_pkr + delivery_fee_pkr + platform_fee_pkr
        ),
    collected_cash_pkr NUMERIC(10,2) NULL
        CONSTRAINT chk_orders_collected_cash CHECK (collected_cash_pkr IS NULL OR collected_cash_pkr >= 0),

    -- Stock & Lifecycle Timestamps
    stock_reserved_at TIMESTAMPTZ NULL,
    stock_restored_at TIMESTAMPTZ NULL,
    accepted_at TIMESTAMPTZ NULL,
    preparing_started_at TIMESTAMPTZ NULL,
    prep_cancel_requested_at TIMESTAMPTZ NULL,
    ready_for_pickup_at TIMESTAMPTZ NULL,
    dispatched_at TIMESTAMPTZ NULL,
    handed_over_at TIMESTAMPTZ NULL,
    issue_window_ends_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL,
    cancelled_at TIMESTAMPTZ NULL,
    failed_handover_at TIMESTAMPTZ NULL,
    failed_handover_reason TEXT NULL
        CONSTRAINT chk_orders_failed_handover_reason CHECK (
            failed_handover_reason IS NULL OR failed_handover_reason IN (
                'CUS_UNREACHABLE',
                'CUS_REFUSED_COD',
                'CUS_PICKUP_NO_SHOW',
                'SEL_FAILED'
            )
        ),
    failed_handover_evidence_note TEXT NULL,
    failed_handover_image_path TEXT NULL,
    failed_handover_admin_status TEXT NULL
        CONSTRAINT chk_orders_failed_handover_admin_status CHECK (
            failed_handover_admin_status IS NULL OR failed_handover_admin_status IN (
                'PENDING_REVIEW',
                'VERIFIED_CUSTOMER_CAUSED',
                'DISMISSED'
            )
        ),
    failed_handover_verified_by UUID NULL REFERENCES public.user_profiles(id),
    failed_handover_verified_at TIMESTAMPTZ NULL,
    complaint_open BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_orders_id_seller UNIQUE (id, seller_id),
    CONSTRAINT uq_orders_id_customer_seller UNIQUE (id, customer_id, seller_id),
    CONSTRAINT uq_orders_customer_idempotency UNIQUE (customer_id, idempotency_key),
    CONSTRAINT fk_orders_delivery_area_city
        FOREIGN KEY (delivery_area_id, city_id) REFERENCES public.faisalabad_areas(id, city_id),
    CONSTRAINT chk_orders_stock_restored CHECK (stock_restored_at IS NULL OR stock_reserved_at IS NOT NULL),
    CONSTRAINT chk_orders_schedule_slots CHECK (
        (schedule_type = 'IMMEDIATE' AND scheduled_slot_start IS NULL AND scheduled_slot_end IS NULL)
        OR (schedule_type = 'SCHEDULED' AND scheduled_slot_start IS NOT NULL AND scheduled_slot_end > scheduled_slot_start)
    ),
    CONSTRAINT chk_orders_state_matrix CHECK (
        (order_status = 'PLACED' AND payment_status = 'COD_PENDING' AND delivery_status = 'NOT_STARTED')
        OR (
            order_status IN ('AWAITING_CUSTOMER_ITEM_APPROVAL', 'ACCEPTED', 'MODIFICATION_REQUESTED')
            AND payment_status = 'COD_PENDING'
            AND delivery_status IN ('NOT_STARTED', 'MISSED_SLOT_REVISED_ETA')
        )
        OR (
            order_status IN ('PREPARING', 'PREP_CANCEL_REQUESTED', 'ADMIN_ESCALATED')
            AND payment_status = 'COD_PENDING'
            AND (
                delivery_status IN ('NOT_STARTED', 'MISSED_SLOT_REVISED_ETA')
                OR (delivery_status = 'AWAITING_PICKUP' AND fulfilment_type = 'PICKUP')
            )
        )
        OR (
            order_status = 'READY_FOR_PICKUP'
            AND fulfilment_type = 'PICKUP'
            AND payment_status = 'COD_PENDING'
            AND delivery_status = 'AWAITING_PICKUP'
        )
        OR (
            order_status IN ('OUT_FOR_DELIVERY', 'DISPATCH_INTERCEPT_REQUESTED')
            AND fulfilment_type = 'DELIVERY'
            AND payment_status = 'COD_PENDING'
            AND delivery_status IN ('DISPATCHED_BY_SELLER', 'MISSED_SLOT_REVISED_ETA')
        )
        OR (
            order_status IN ('DELIVERED_PENDING_CONFIRM', 'COMPLETED')
            AND payment_status IN (
                'COD_COLLECTED',
                'DISCREPANCY_REPORTED',
                'UNDER_ADMIN_INVESTIGATION',
                'RESOLVED_ADJUSTED',
                'RESOLVED_CONFIRMED'
            )
            AND delivery_status = 'HANDED_OVER'
        )
        OR (
            order_status IN ('REJECTED', 'EXPIRED_NO_RESPONSE', 'CANCELLED')
            AND payment_status = 'NOT_APPLICABLE_CANCELLED'
            AND delivery_status = 'NOT_FULFILLED_CANCELLED'
        )
        OR (
            order_status = 'FAILED_HANDOVER'
            AND payment_status = 'NOT_APPLICABLE_CANCELLED'
            AND delivery_status = 'FAILED_ATTEMPT'
        )
    )
);

CREATE INDEX IF NOT EXISTS ix_orders_customer_status
    ON public.orders (customer_id, order_status, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_orders_seller_queue
    ON public.orders (seller_id, order_status, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_orders_reliability_30d
    ON public.orders (seller_id, accepted_at, created_at)
    WHERE order_status <> 'PLACED';

CREATE INDEX IF NOT EXISTS ix_orders_op09_30d
    ON public.orders (customer_id, failed_handover_at)
    WHERE order_status = 'FAILED_HANDOVER' AND failed_handover_admin_status = 'VERIFIED_CUSTOMER_CAUSED';

-- 23. order_item_snapshots
CREATE TABLE IF NOT EXISTS public.order_item_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    listing_id UUID NOT NULL,
    global_product_id UUID NULL REFERENCES public.global_products(id) ON DELETE SET NULL,
    snapshot_name_en TEXT NOT NULL,
    snapshot_name_ur TEXT NOT NULL,
    snapshot_unit_type TEXT NOT NULL,
    snapshot_custom_unit TEXT NULL,
    snapshot_unit_price_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_order_item_snapshots_price CHECK (snapshot_unit_price_pkr > 0),
    original_quantity NUMERIC(10,3) NOT NULL
        CONSTRAINT chk_order_item_snapshots_orig_qty CHECK (original_quantity >= 0),
    original_line_total_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_order_item_snapshots_orig_total CHECK (
            original_line_total_pkr = ROUND(snapshot_unit_price_pkr * original_quantity, 2)
        ),
    added_via_proposal_id UUID NULL,
    active_quantity NUMERIC(10,3) NOT NULL
        CONSTRAINT chk_order_item_snapshots_active_qty CHECK (active_quantity >= 0),
    active_line_total_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_order_item_snapshots_active_total CHECK (
            active_line_total_pkr = ROUND(snapshot_unit_price_pkr * active_quantity, 2)
        ),
    line_status TEXT NOT NULL DEFAULT 'ACTIVE'
        CONSTRAINT chk_order_item_snapshots_line_status CHECK (
            line_status IN ('ACTIVE', 'REMOVED_UNAVAILABLE', 'REMOVED_BY_MODIFICATION')
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_order_item_snapshots_order_listing UNIQUE (order_id, listing_id),
    CONSTRAINT uq_order_item_snapshots_composite UNIQUE (id, order_id, listing_id, seller_id),
    CONSTRAINT fk_order_item_snapshots_order_seller
        FOREIGN KEY (order_id, seller_id) REFERENCES public.orders(id, seller_id),
    CONSTRAINT fk_order_item_snapshots_listing_seller
        FOREIGN KEY (listing_id, seller_id) REFERENCES public.seller_listings(id, seller_id) ON DELETE RESTRICT,
    CONSTRAINT chk_order_item_snapshots_orig_or_proposal CHECK (
        original_quantity > 0 OR added_via_proposal_id IS NOT NULL
    )
);

-- 24. stock_movements (Append-Only Inventory Ledger)
CREATE TABLE IF NOT EXISTS public.stock_movements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    listing_id UUID NOT NULL,
    order_item_snapshot_id UUID NOT NULL,
    movement_type TEXT NOT NULL
        CONSTRAINT chk_stock_movements_type CHECK (
            movement_type IN ('RESERVE', 'RESTORE', 'RESERVE_ADJUST', 'RESTORE_ADJUST')
        ),
    operation_id UUID NULL,
    quantity_delta NUMERIC(10,3) NOT NULL
        CONSTRAINT chk_stock_movements_nonzero CHECK (quantity_delta <> 0),
    reversed_movement_id UUID NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_stock_movements_composite UNIQUE (id, order_id, listing_id, seller_id),
    CONSTRAINT fk_stock_movements_order_seller
        FOREIGN KEY (order_id, seller_id) REFERENCES public.orders(id, seller_id),
    CONSTRAINT fk_stock_movements_listing_seller
        FOREIGN KEY (listing_id, seller_id) REFERENCES public.seller_listings(id, seller_id),
    CONSTRAINT fk_stock_movements_snapshot_composite
        FOREIGN KEY (order_item_snapshot_id, order_id, listing_id, seller_id)
        REFERENCES public.order_item_snapshots(id, order_id, listing_id, seller_id),
    CONSTRAINT fk_stock_movements_reversed_composite
        FOREIGN KEY (reversed_movement_id, order_id, listing_id, seller_id)
        REFERENCES public.stock_movements(id, order_id, listing_id, seller_id),
    CONSTRAINT chk_stock_movements_not_self CHECK (
        reversed_movement_id IS NULL OR reversed_movement_id <> id
    ),
    CONSTRAINT chk_stock_movements_sign_and_reversal CHECK (
        (movement_type IN ('RESERVE', 'RESERVE_ADJUST') AND quantity_delta < 0 AND reversed_movement_id IS NULL)
        OR (movement_type IN ('RESTORE', 'RESTORE_ADJUST') AND quantity_delta > 0 AND reversed_movement_id IS NOT NULL)
    ),
    CONSTRAINT chk_stock_movements_operation_id CHECK (
        (movement_type IN ('RESERVE', 'RESTORE') AND operation_id IS NULL)
        OR (movement_type IN ('RESERVE_ADJUST', 'RESTORE_ADJUST') AND operation_id IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_movements_initial
    ON public.stock_movements (order_id, listing_id, movement_type)
    WHERE movement_type IN ('RESERVE', 'RESTORE');

CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_movements_adjust_reserve_op
    ON public.stock_movements (order_id, listing_id, operation_id)
    WHERE movement_type = 'RESERVE_ADJUST';

CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_movements_adjust_restore_op
    ON public.stock_movements (order_id, listing_id, operation_id, reversed_movement_id)
    WHERE movement_type = 'RESTORE_ADJUST';

CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_movements_reversed_id
    ON public.stock_movements (reversed_movement_id)
    WHERE reversed_movement_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_stock_movements_listing_unresolved
    ON public.stock_movements (listing_id, movement_type)
    WHERE movement_type IN ('RESERVE', 'RESERVE_ADJUST');

-- 25. order_change_proposals
CREATE TABLE IF NOT EXISTS public.order_change_proposals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    proposal_type TEXT NOT NULL
        CONSTRAINT chk_order_change_proposals_type CHECK (
            proposal_type IN ('UNAVAILABLE_ASK_FIRST', 'CUSTOMER_MODIFICATION')
        ),
    origin_state TEXT NOT NULL
        CONSTRAINT chk_order_change_proposals_origin CHECK (
            origin_state IN ('PLACED', 'ACCEPTED', 'PREPARING')
        ),
    initiated_by UUID NOT NULL REFERENCES public.user_profiles(id),
    status TEXT NOT NULL DEFAULT 'PENDING'
        CONSTRAINT chk_order_change_proposals_status CHECK (
            status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'CANCELLED')
        ),
    proposed_subtotal_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_order_change_proposals_subtotal CHECK (proposed_subtotal_pkr >= 0),
    promised_eta_at TIMESTAMPTZ NULL,
    reason_note TEXT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    responded_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_order_change_proposals_id_order UNIQUE (id, order_id),
    CONSTRAINT uq_order_change_proposals_id_seller UNIQUE (id, seller_id),
    CONSTRAINT fk_order_change_proposals_order_seller
        FOREIGN KEY (order_id, seller_id) REFERENCES public.orders(id, seller_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_order_change_proposals_active
    ON public.order_change_proposals (order_id)
    WHERE status = 'PENDING';

-- Deferred composite FK from table 23 (order_item_snapshots) to table 25 (order_change_proposals)
ALTER TABLE public.order_item_snapshots
    ADD CONSTRAINT fk_order_item_snapshots_proposal
    FOREIGN KEY (added_via_proposal_id, order_id)
    REFERENCES public.order_change_proposals(id, order_id);

-- 26. order_change_proposal_items
CREATE TABLE IF NOT EXISTS public.order_change_proposal_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    proposal_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    action TEXT NOT NULL
        CONSTRAINT chk_order_change_proposal_items_action CHECK (
            action IN ('REMOVE', 'SUBSTITUTE', 'SET_QTY', 'ADD')
        ),
    source_listing_id UUID NULL,
    target_listing_id UUID NULL,
    old_quantity NUMERIC(10,3) NOT NULL DEFAULT 0
        CONSTRAINT chk_order_change_proposal_items_old_qty CHECK (old_quantity >= 0),
    new_quantity NUMERIC(10,3) NOT NULL DEFAULT 0
        CONSTRAINT chk_order_change_proposal_items_new_qty CHECK (new_quantity >= 0),
    target_unit_price_pkr NUMERIC(10,2) NULL,
    CONSTRAINT fk_proposal_items_proposal_seller
        FOREIGN KEY (proposal_id, seller_id)
        REFERENCES public.order_change_proposals(id, seller_id) ON DELETE CASCADE,
    CONSTRAINT fk_proposal_items_source_listing
        FOREIGN KEY (source_listing_id, seller_id)
        REFERENCES public.seller_listings(id, seller_id),
    CONSTRAINT fk_proposal_items_target_listing
        FOREIGN KEY (target_listing_id, seller_id)
        REFERENCES public.seller_listings(id, seller_id)
);

-- 27. order_status_history (Append-Only Audit Trail)
CREATE TABLE IF NOT EXISTS public.order_status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL REFERENCES public.orders(id),
    from_order_status TEXT NULL,
    to_order_status TEXT NOT NULL,
    from_payment_status TEXT NULL,
    to_payment_status TEXT NOT NULL,
    from_delivery_status TEXT NULL,
    to_delivery_status TEXT NOT NULL,
    actor_user_id UUID NULL REFERENCES public.user_profiles(id),
    actor_role TEXT NOT NULL
        CONSTRAINT chk_order_status_history_actor_role CHECK (
            actor_role IN ('customer', 'seller', 'operational_admin', 'super_admin', 'system')
        ),
    reason_code TEXT NULL,
    note TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_order_status_history_order_created
    ON public.order_status_history (order_id, created_at ASC);
