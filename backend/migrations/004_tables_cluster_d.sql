-- 004_tables_cluster_d.sql
-- Tables 28-37: Cluster D (Complaints, COD Discrepancies, Evidence, Reviews, Moderation, Monitors, Jobs, Notifications, Audit)
-- Source of truth: docs/05_DATABASE_ERD.md v1.7 Section 4

-- 28. order_complaints
CREATE TABLE IF NOT EXISTS public.order_complaints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    complaint_type TEXT NOT NULL
        CONSTRAINT chk_order_complaints_type CHECK (
            complaint_type IN ('SPOILED_ITEM', 'WRONG_WEIGHT', 'MISSING_ITEM', 'LATE_HANDOVER', 'BEHAVIOR', 'OTHER')
        ),
    description TEXT NOT NULL,
    seller_response TEXT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN'
        CONSTRAINT chk_order_complaints_status CHECK (
            status IN ('OPEN', 'UNDER_ADMIN_REVIEW', 'RESOLVED_DISMISSED', 'RESOLVED_SELLER_REMEDY', 'RESOLVED_SELLER_HOLD')
        ),
    admin_verdict_notes TEXT NULL,
    resolved_by UUID NULL REFERENCES public.user_profiles(id),
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_order_complaints_order_parties
        FOREIGN KEY (order_id, customer_id, seller_id)
        REFERENCES public.orders(id, customer_id, seller_id)
);

CREATE INDEX IF NOT EXISTS ix_order_complaints_open
    ON public.order_complaints (status, created_at ASC)
    WHERE status IN ('OPEN', 'UNDER_ADMIN_REVIEW');

-- 29. cod_discrepancies
CREATE TABLE IF NOT EXISTS public.cod_discrepancies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL UNIQUE REFERENCES public.orders(id),
    reported_by UUID NOT NULL REFERENCES public.user_profiles(id),
    reported_by_role TEXT NOT NULL
        CONSTRAINT chk_cod_discrepancies_reporter_role CHECK (reported_by_role IN ('customer', 'seller')),
    expected_cash_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_cod_discrepancies_expected CHECK (expected_cash_pkr >= 0),
    claimed_cash_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_cod_discrepancies_claimed CHECK (claimed_cash_pkr >= 0),
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'DISCREPANCY_REPORTED'
        CONSTRAINT chk_cod_discrepancies_status CHECK (
            status IN ('DISCREPANCY_REPORTED', 'UNDER_ADMIN_INVESTIGATION', 'RESOLVED_ADJUSTED', 'RESOLVED_CONFIRMED')
        ),
    admin_adjusted_cash_pkr NUMERIC(10,2) NULL
        CONSTRAINT chk_cod_discrepancies_adjusted CHECK (admin_adjusted_cash_pkr IS NULL OR admin_adjusted_cash_pkr >= 0),
    admin_verdict_notes TEXT NULL,
    resolved_by UUID NULL REFERENCES public.user_profiles(id),
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_cod_discrepancies_overdue
    ON public.cod_discrepancies (created_at ASC)
    WHERE status = 'DISCREPANCY_REPORTED';

-- 30. dispute_evidence_files
CREATE TABLE IF NOT EXISTS public.dispute_evidence_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    complaint_id UUID NULL REFERENCES public.order_complaints(id) ON DELETE CASCADE,
    cod_discrepancy_id UUID NULL REFERENCES public.cod_discrepancies(id) ON DELETE CASCADE,
    uploaded_by UUID NOT NULL REFERENCES public.user_profiles(id),
    storage_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size_bytes INT NOT NULL
        CONSTRAINT chk_dispute_evidence_files_size CHECK (file_size_bytes > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_dispute_evidence_files_xor CHECK (num_nonnulls(complaint_id, cod_discrepancy_id) = 1)
);

-- 31. reviews
CREATE TABLE IF NOT EXISTS public.reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL UNIQUE,
    customer_id UUID NOT NULL,
    seller_id UUID NOT NULL,
    rating SMALLINT NOT NULL
        CONSTRAINT chk_reviews_rating CHECK (rating BETWEEN 1 AND 5),
    comment_text TEXT NULL,
    image_paths JSONB NOT NULL DEFAULT '[]'::jsonb,
    moderation_status TEXT NOT NULL DEFAULT 'PUBLISHED'
        CONSTRAINT chk_reviews_moderation_status CHECK (moderation_status IN ('PUBLISHED', 'HIDDEN_BY_ADMIN')),
    moderated_by UUID NULL REFERENCES public.user_profiles(id),
    moderation_reason TEXT NULL,
    moderated_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_reviews_order_parties
        FOREIGN KEY (order_id, customer_id, seller_id)
        REFERENCES public.orders(id, customer_id, seller_id)
);

CREATE INDEX IF NOT EXISTS ix_reviews_seller_published
    ON public.reviews (seller_id, created_at DESC)
    WHERE moderation_status = 'PUBLISHED';

-- 32. moderation_actions
CREATE TABLE IF NOT EXISTS public.moderation_actions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    target_seller_id UUID NULL,
    trigger_source TEXT NOT NULL
        CONSTRAINT chk_moderation_actions_trigger CHECK (
            trigger_source IN (
                'OP09_3_FAILED_HANDOVERS',
                'COMPLAINT_VERDICT',
                'COD_DISCREPANCY',
                'SELLER_VERIFICATION',
                'LISTING_MODERATION',
                'MANUAL'
            )
        ),
    action_type TEXT NOT NULL
        CONSTRAINT chk_moderation_actions_type CHECK (
            action_type IN (
                'DISMISSED_NO_ACTION',
                'FORMAL_WARNING',
                'TEMP_CUSTOMER_RESTRICTION',
                'TEMP_SELLER_HOLD',
                'INDEFINITE_SUSPENSION',
                'PERMANENT_BAN',
                'REINSTATED'
            )
        ),
    duration_days INT NULL,
    expires_at TIMESTAMPTZ NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    reason TEXT NOT NULL,
    acted_by UUID NOT NULL REFERENCES public.user_profiles(id),
    acted_by_role TEXT NOT NULL
        CONSTRAINT chk_moderation_actions_acted_role CHECK (acted_by_role IN ('operational_admin', 'super_admin')),
    lifted_by UUID NULL REFERENCES public.user_profiles(id),
    lifted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_moderation_actions_seller_owner
        FOREIGN KEY (target_seller_id, target_user_id)
        REFERENCES public.seller_profiles(id, user_id),
    CONSTRAINT chk_moderation_actions_temp_cust_limit CHECK (
        action_type <> 'TEMP_CUSTOMER_RESTRICTION'
        OR (duration_days BETWEEN 1 AND 14 AND expires_at IS NOT NULL)
    ),
    CONSTRAINT chk_moderation_actions_super_admin_only CHECK (
        action_type NOT IN ('INDEFINITE_SUSPENSION', 'PERMANENT_BAN')
        OR acted_by_role = 'super_admin'
    )
);

-- 33. order_monitor_states
CREATE TABLE IF NOT EXISTS public.order_monitor_states (
    order_id UUID PRIMARY KEY REFERENCES public.orders(id),
    escalation_paused_at TIMESTAMPTZ NULL,
    preparing_paused_seconds INT NOT NULL DEFAULT 0
        CONSTRAINT chk_order_monitor_states_prep_paused CHECK (preparing_paused_seconds >= 0),
    pickup_paused_seconds INT NOT NULL DEFAULT 0
        CONSTRAINT chk_order_monitor_states_pickup_paused CHECK (pickup_paused_seconds >= 0),
    accepted_warned_at TIMESTAMPTZ NULL,
    preparing_warned_at TIMESTAMPTZ NULL,
    dispatched_warned_at TIMESTAMPTZ NULL,
    pickup_noshow_prompted_at TIMESTAMPTZ NULL,
    pickup_admin_flagged_at TIMESTAMPTZ NULL,
    discrepancy_overdue_flagged_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 34. scheduled_jobs
CREATE TABLE IF NOT EXISTS public.scheduled_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL REFERENCES public.orders(id),
    job_type TEXT NOT NULL
        CONSTRAINT chk_scheduled_jobs_type CHECK (
            job_type IN (
                'OP01_SELLER_RESPONSE',
                'D20_MODIFICATION_TIMEOUT',
                'OP05_UNAVAILABLE_TIMEOUT',
                'OP03_PREP_CANCEL_SELLER',
                'OP03_PREP_CANCEL_ADMIN',
                'OP04_DISPATCH_INTERCEPT',
                'OP07_MISSED_SLOT_CHECK',
                'OP06_HANDOVER_AUTOCOMPLETE'
            )
        ),
    status TEXT NOT NULL DEFAULT 'PENDING'
        CONSTRAINT chk_scheduled_jobs_status CHECK (status IN ('PENDING', 'EXECUTED', 'CANCELLED', 'FAILED')),
    run_at TIMESTAMPTZ NOT NULL,
    next_retry_at TIMESTAMPTZ NOT NULL,
    attempts SMALLINT NOT NULL DEFAULT 0
        CONSTRAINT chk_scheduled_jobs_attempts CHECK (attempts >= 0),
    max_attempts SMALLINT NOT NULL DEFAULT 5
        CONSTRAINT chk_scheduled_jobs_max_attempts CHECK (max_attempts >= 1),
    last_error TEXT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    executed_at TIMESTAMPTZ NULL,
    cancelled_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduled_jobs_active_order_type
    ON public.scheduled_jobs (order_id, job_type)
    WHERE status = 'PENDING';

CREATE INDEX IF NOT EXISTS ix_scheduled_jobs_due
    ON public.scheduled_jobs (next_retry_at)
    WHERE status = 'PENDING';

-- 35. notifications
CREATE TABLE IF NOT EXISTS public.notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    target_role TEXT NOT NULL
        CONSTRAINT chk_notifications_target_role CHECK (
            target_role IN ('customer', 'seller', 'operational_admin', 'super_admin')
        ),
    order_id UUID NULL REFERENCES public.orders(id),
    idempotency_key TEXT NOT NULL UNIQUE,
    title_en TEXT NOT NULL,
    title_ur TEXT NOT NULL,
    body_en TEXT NOT NULL,
    body_ur TEXT NOT NULL,
    deep_link_route TEXT NOT NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    read_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_notifications_outbox_composite UNIQUE (id, user_id, target_role, idempotency_key)
);

CREATE INDEX IF NOT EXISTS ix_notifications_user_feed
    ON public.notifications (user_id, target_role, created_at DESC);

-- 36. notification_outbox
CREATE TABLE IF NOT EXISTS public.notification_outbox (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    notification_id UUID NOT NULL UNIQUE,
    idempotency_key TEXT NOT NULL UNIQUE,
    target_user_id UUID NOT NULL,
    target_role TEXT NOT NULL
        CONSTRAINT chk_notification_outbox_target_role CHECK (
            target_role IN ('customer', 'seller', 'operational_admin', 'super_admin')
        ),
    payload_json JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING'
        CONSTRAINT chk_notification_outbox_status CHECK (status IN ('PENDING', 'SENT', 'FAILED')),
    attempts SMALLINT NOT NULL DEFAULT 0
        CONSTRAINT chk_notification_outbox_attempts CHECK (attempts >= 0),
    max_attempts SMALLINT NOT NULL DEFAULT 5
        CONSTRAINT chk_notification_outbox_max_attempts CHECK (max_attempts >= 1),
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_error TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at TIMESTAMPTZ NULL,
    CONSTRAINT fk_notification_outbox_parent
        FOREIGN KEY (notification_id, target_user_id, target_role, idempotency_key)
        REFERENCES public.notifications(id, user_id, target_role, idempotency_key)
);

CREATE INDEX IF NOT EXISTS ix_notification_outbox_due
    ON public.notification_outbox (next_retry_at)
    WHERE status = 'PENDING';

-- 37. admin_audit_logs (Append-Only Governance Log)
CREATE TABLE IF NOT EXISTS public.admin_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    admin_role TEXT NOT NULL
        CONSTRAINT chk_admin_audit_logs_role CHECK (admin_role IN ('operational_admin', 'super_admin')),
    action_type TEXT NOT NULL,
    target_entity_type TEXT NOT NULL,
    target_entity_id UUID NULL,
    before_json JSONB NULL,
    after_json JSONB NULL,
    reason TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_admin_audit_logs_created
    ON public.admin_audit_logs (created_at DESC);
