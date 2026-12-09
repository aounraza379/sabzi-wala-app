-- 002_tables_cluster_a_b.sql
-- Tables 1-19: Cluster A (Identity, RBAC, Geography, Config) & Cluster B (Sellers, Verification, Catalogue)
-- Source of truth: docs/05_DATABASE_ERD.md v1.7 Section 4

-- =============================================================================
-- CLUSTER A: Identity, RBAC, Geography & Platform Configuration (Tables 1-8)
-- =============================================================================

-- 1. user_profiles
CREATE TABLE IF NOT EXISTS public.user_profiles (
    id UUID PRIMARY KEY,
    full_name TEXT NULL,
    email TEXT NULL,
    contact_phone TEXT NULL,
    preferred_language TEXT NOT NULL DEFAULT 'en'
        CONSTRAINT chk_user_profiles_lang CHECK (preferred_language IN ('en', 'ur')),
    is_restricted BOOLEAN NOT NULL DEFAULT FALSE,
    restriction_until TIMESTAMPTZ NULL,
    restriction_reason TEXT NULL,
    is_banned BOOLEAN NOT NULL DEFAULT FALSE,
    ban_reason TEXT NULL,
    failed_handover_review_needed BOOLEAN NOT NULL DEFAULT FALSE,
    deletion_requested_at TIMESTAMPTZ NULL,
    deleted_at TIMESTAMPTZ NULL,
    anonymized_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_user_profiles_email_active
    ON public.user_profiles (LOWER(email))
    WHERE email IS NOT NULL AND anonymized_at IS NULL;

-- 2. user_roles
CREATE TABLE IF NOT EXISTS public.user_roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    role TEXT NOT NULL
        CONSTRAINT chk_user_roles_role CHECK (role IN ('customer', 'seller', 'operational_admin', 'super_admin')),
    granted_by UUID NULL REFERENCES public.user_profiles(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at TIMESTAMPTZ NULL,
    revoked_by UUID NULL REFERENCES public.user_profiles(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_user_roles_active
    ON public.user_roles (user_id, role)
    WHERE revoked_at IS NULL;

-- 3. cities
CREATE TABLE IF NOT EXISTS public.cities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT NOT NULL UNIQUE,
    name_en TEXT NOT NULL,
    name_ur TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Karachi',
    center_lat DOUBLE PRECISION NOT NULL,
    center_lng DOUBLE PRECISION NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. faisalabad_areas
CREATE TABLE IF NOT EXISTS public.faisalabad_areas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    city_id UUID NOT NULL REFERENCES public.cities(id),
    name_en TEXT NOT NULL,
    name_ur TEXT NOT NULL,
    centroid_lat DOUBLE PRECISION NOT NULL,
    centroid_lng DOUBLE PRECISION NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_faisalabad_areas_id_city UNIQUE (id, city_id),
    CONSTRAINT uq_faisalabad_areas_city_name UNIQUE (city_id, name_en)
);

CREATE INDEX IF NOT EXISTS ix_faisalabad_areas_city_active
    ON public.faisalabad_areas (city_id, is_active);

-- 5. user_addresses
CREATE TABLE IF NOT EXISTS public.user_addresses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    city_id UUID NOT NULL REFERENCES public.cities(id),
    area_id UUID NOT NULL,
    label TEXT NOT NULL,
    street_address TEXT NOT NULL,
    landmark TEXT NULL,
    lat DOUBLE PRECISION NULL,
    lng DOUBLE PRECISION NULL,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at TIMESTAMPTZ NULL,
    anonymized_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_user_addresses_area_city
        FOREIGN KEY (area_id, city_id) REFERENCES public.faisalabad_areas(id, city_id),
    CONSTRAINT chk_user_addresses_pii_active CHECK (
        (anonymized_at IS NULL AND lat IS NOT NULL AND lng IS NOT NULL)
        OR (
            anonymized_at IS NOT NULL
            AND street_address = '[REDACTED]'
            AND landmark IS NULL
            AND lat IS NULL
            AND lng IS NULL
            AND is_default = FALSE
            AND deleted_at IS NOT NULL
        )
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_user_addresses_default
    ON public.user_addresses (user_id)
    WHERE is_default = TRUE AND deleted_at IS NULL;

-- 6. user_device_tokens
CREATE TABLE IF NOT EXISTS public.user_device_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    fcm_token TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL
        CONSTRAINT chk_user_device_tokens_platform CHECK (platform IN ('android', 'ios', 'web')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_user_device_tokens_user_active
    ON public.user_device_tokens (user_id)
    WHERE is_active = TRUE;

-- 7. user_security_events (Append-Only)
CREATE TABLE IF NOT EXISTS public.user_security_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.user_profiles(id),
    event_type TEXT NOT NULL
        CONSTRAINT chk_user_security_events_type CHECK (
            event_type IN (
                'LOGIN_SUCCESS',
                'PASSWORD_CHANGED',
                'SELLER_MODE_ACTIVATED',
                'DELETION_REQUESTED',
                'ACCOUNT_ANONYMIZED',
                'ACCOUNT_RESTRICTED',
                'ACCOUNT_BANNED'
            )
        ),
    ip_address TEXT NULL,
    user_agent TEXT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_user_security_events_user_created
    ON public.user_security_events (user_id, created_at DESC);

-- 8. platform_settings (Singleton Config)
CREATE TABLE IF NOT EXISTS public.platform_settings (
    singleton_key TEXT PRIMARY KEY DEFAULT 'default'
        CONSTRAINT chk_platform_settings_singleton CHECK (singleton_key = 'default'),
    gps_snap_threshold_km NUMERIC(5,2) NOT NULL DEFAULT 3.00
        CONSTRAINT chk_platform_settings_gps CHECK (gps_snap_threshold_km > 0),
    pickup_default_radius_km NUMERIC(5,2) NOT NULL DEFAULT 10.00
        CONSTRAINT chk_platform_settings_pickup_default CHECK (pickup_default_radius_km > 0),
    pickup_city_cap_km NUMERIC(5,2) NOT NULL DEFAULT 25.00
        CONSTRAINT chk_platform_settings_pickup_cap CHECK (pickup_city_cap_km > 0),
    weight_distance NUMERIC(4,3) NOT NULL DEFAULT 0.400,
    weight_rating NUMERIC(4,3) NOT NULL DEFAULT 0.350,
    weight_reliability NUMERIC(4,3) NOT NULL DEFAULT 0.250,
    rating_prior NUMERIC(3,2) NOT NULL DEFAULT 4.00,
    rating_smoothing_m INT NOT NULL DEFAULT 5
        CONSTRAINT chk_platform_settings_rating_m CHECK (rating_smoothing_m >= 0),
    reliability_prior NUMERIC(4,3) NOT NULL DEFAULT 0.850,
    reliability_smoothing_m INT NOT NULL DEFAULT 5
        CONSTRAINT chk_platform_settings_reliability_m CHECK (reliability_smoothing_m >= 0),
    default_commission_rate_bps INT NOT NULL DEFAULT 0
        CONSTRAINT chk_platform_settings_commission CHECK (default_commission_rate_bps BETWEEN 0 AND 10000),
    default_platform_fee_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00
        CONSTRAINT chk_platform_settings_fee CHECK (default_platform_fee_pkr >= 0),
    updated_by UUID NULL REFERENCES public.user_profiles(id),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_platform_settings_weights_sum
        CHECK (ABS((weight_distance + weight_rating + weight_reliability) - 1.000) <= 0.001)
);

-- =============================================================================
-- CLUSTER B: Seller Profiles, Verification, Availability & Hybrid Catalogue (Tables 9-19)
-- =============================================================================

-- 9. seller_profiles
CREATE TABLE IF NOT EXISTS public.seller_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL UNIQUE REFERENCES public.user_profiles(id),
    city_id UUID NOT NULL REFERENCES public.cities(id),
    area_id UUID NOT NULL,
    shop_name_en TEXT NOT NULL,
    shop_name_ur TEXT NOT NULL,
    owner_full_name TEXT NULL,
    contact_phone TEXT NULL,
    shop_address TEXT NULL,
    lat DOUBLE PRECISION NULL,
    lng DOUBLE PRECISION NULL,
    verification_status TEXT NOT NULL DEFAULT 'PENDING_VERIFICATION'
        CONSTRAINT chk_seller_profiles_verification CHECK (
            verification_status IN (
                'PENDING_VERIFICATION',
                'ADDITIONAL_VERIFICATION_REQUIRED',
                'VERIFIED_ACTIVE',
                'REJECTED',
                'ON_HOLD',
                'SUSPENDED'
            )
        ),
    is_manually_open BOOLEAN NOT NULL DEFAULT TRUE,
    temp_closed_until TIMESTAMPTZ NULL,
    temp_close_reason TEXT NULL,
    vacation_start_date DATE NULL,
    vacation_end_date DATE NULL,
    pickup_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    delivery_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    max_delivery_radius_km NUMERIC(5,2) NULL
        CONSTRAINT chk_seller_profiles_radius CHECK (max_delivery_radius_km IS NULL OR max_delivery_radius_km > 0),
    default_delivery_fee_pkr NUMERIC(10,2) NOT NULL DEFAULT 0.00
        CONSTRAINT chk_seller_profiles_delivery_fee CHECK (default_delivery_fee_pkr >= 0),
    min_order_amount_pkr NUMERIC(10,2) NULL
        CONSTRAINT chk_seller_profiles_min_order CHECK (min_order_amount_pkr IS NULL OR min_order_amount_pkr >= 0),
    rating_count INT NOT NULL DEFAULT 0
        CONSTRAINT chk_seller_profiles_rating_count CHECK (rating_count >= 0),
    rating_sum INT NOT NULL DEFAULT 0
        CONSTRAINT chk_seller_profiles_rating_sum CHECK (rating_sum >= 0),
    deleted_at TIMESTAMPTZ NULL,
    anonymized_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_seller_profiles_id_user UNIQUE (id, user_id),
    CONSTRAINT fk_seller_profiles_area_city
        FOREIGN KEY (area_id, city_id) REFERENCES public.faisalabad_areas(id, city_id),
    CONSTRAINT chk_seller_profiles_pii_active CHECK (
        (
            anonymized_at IS NULL
            AND owner_full_name IS NOT NULL
            AND contact_phone IS NOT NULL
            AND shop_address IS NOT NULL
            AND lat IS NOT NULL
            AND lng IS NOT NULL
        )
        OR (
            anonymized_at IS NOT NULL
            AND owner_full_name IS NULL
            AND contact_phone IS NULL
            AND shop_address IS NULL
            AND lat IS NULL
            AND lng IS NULL
            AND verification_status = 'SUSPENDED'
            AND is_manually_open = FALSE
            AND deleted_at IS NOT NULL
        )
    ),
    CONSTRAINT chk_seller_profiles_vacation CHECK (
        (vacation_start_date IS NULL AND vacation_end_date IS NULL)
        OR (vacation_start_date IS NOT NULL AND vacation_end_date IS NOT NULL AND vacation_end_date >= vacation_start_date)
    ),
    CONSTRAINT chk_seller_profiles_fulfilment CHECK (pickup_enabled = TRUE OR delivery_enabled = TRUE)
);

CREATE INDEX IF NOT EXISTS ix_seller_profiles_discovery
    ON public.seller_profiles (city_id, verification_status, deleted_at, lat, lng)
    WHERE verification_status = 'VERIFIED_ACTIVE' AND deleted_at IS NULL;

-- 10. seller_verification_requests
CREATE TABLE IF NOT EXISTS public.seller_verification_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    verification_tier TEXT NOT NULL
        CONSTRAINT chk_seller_verif_tier CHECK (verification_tier IN ('BASIC', 'ADDITIONAL')),
    status TEXT NOT NULL DEFAULT 'PENDING'
        CONSTRAINT chk_seller_verif_status CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'SUPERSEDED')),
    request_reason TEXT NULL,
    admin_notes TEXT NULL,
    reviewed_by UUID NULL REFERENCES public.user_profiles(id),
    reviewed_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_seller_verif_req_id_seller UNIQUE (id, seller_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_seller_verif_pending
    ON public.seller_verification_requests (seller_id)
    WHERE status = 'PENDING';

-- 11. seller_verification_documents
CREATE TABLE IF NOT EXISTS public.seller_verification_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    verification_request_id UUID NOT NULL,
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    doc_type TEXT NOT NULL
        CONSTRAINT chk_seller_verif_docs_type CHECK (
            doc_type IN ('CNIC_FRONT', 'CNIC_BACK', 'SHOPFRONT_PHOTO', 'UTILITY_BILL', 'OTHER')
        ),
    storage_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size_bytes INT NOT NULL
        CONSTRAINT chk_seller_verif_docs_size CHECK (file_size_bytes > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_seller_verif_docs_req_seller
        FOREIGN KEY (verification_request_id, seller_id)
        REFERENCES public.seller_verification_requests(id, seller_id)
);

-- 12. seller_opening_hours
CREATE TABLE IF NOT EXISTS public.seller_opening_hours (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    day_of_week SMALLINT NOT NULL
        CONSTRAINT chk_seller_opening_hours_dow CHECK (day_of_week BETWEEN 0 AND 6),
    open_time TIME NOT NULL,
    close_time TIME NOT NULL,
    CONSTRAINT chk_seller_opening_hours_range CHECK (close_time > open_time)
);

CREATE INDEX IF NOT EXISTS ix_seller_opening_hours_seller_day
    ON public.seller_opening_hours (seller_id, day_of_week, open_time);

-- 13. seller_service_areas
CREATE TABLE IF NOT EXISTS public.seller_service_areas (
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    area_id UUID NOT NULL REFERENCES public.faisalabad_areas(id),
    delivery_fee_override_pkr NUMERIC(10,2) NULL
        CONSTRAINT chk_seller_service_areas_fee CHECK (delivery_fee_override_pkr IS NULL OR delivery_fee_override_pkr >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (seller_id, area_id)
);

CREATE INDEX IF NOT EXISTS ix_seller_service_areas_area
    ON public.seller_service_areas (area_id, seller_id);

-- 14. marketplace_categories
CREATE TABLE IF NOT EXISTS public.marketplace_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_id UUID NULL REFERENCES public.marketplace_categories(id),
    slug TEXT NOT NULL UNIQUE,
    name_en TEXT NOT NULL,
    name_ur TEXT NOT NULL,
    display_order INT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 15. seller_categories
CREATE TABLE IF NOT EXISTS public.seller_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    name_en TEXT NOT NULL,
    name_ur TEXT NOT NULL,
    display_order INT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_seller_categories_id_seller UNIQUE (id, seller_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_seller_categories_name
    ON public.seller_categories (seller_id, LOWER(name_en))
    WHERE deleted_at IS NULL;

-- 16. global_products
CREATE TABLE IF NOT EXISTS public.global_products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    marketplace_category_id UUID NOT NULL REFERENCES public.marketplace_categories(id),
    canonical_name_en TEXT NOT NULL,
    canonical_name_ur TEXT NOT NULL,
    roman_urdu_aliases TEXT NOT NULL DEFAULT '',
    default_unit_type TEXT NOT NULL
        CONSTRAINT chk_global_products_unit CHECK (
            default_unit_type IN ('kg', '500g', '250g', '100g', 'dozen', 'piece', 'bundle')
        ),
    reference_image_path TEXT NULL,
    current_version INT NOT NULL DEFAULT 1
        CONSTRAINT chk_global_products_version CHECK (current_version >= 1),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NULL REFERENCES public.user_profiles(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_global_products_search_trgm
    ON public.global_products
    USING GIN ((canonical_name_en || ' ' || canonical_name_ur || ' ' || roman_urdu_aliases) gin_trgm_ops);

-- 17. global_product_versions (Append-Only)
CREATE TABLE IF NOT EXISTS public.global_product_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    global_product_id UUID NOT NULL REFERENCES public.global_products(id),
    version_number INT NOT NULL
        CONSTRAINT chk_global_product_versions_num CHECK (version_number >= 1),
    canonical_name_en TEXT NOT NULL,
    canonical_name_ur TEXT NOT NULL,
    roman_urdu_aliases TEXT NOT NULL DEFAULT '',
    default_unit_type TEXT NOT NULL,
    reference_image_path TEXT NULL,
    change_summary TEXT NULL,
    published_by UUID NULL REFERENCES public.user_profiles(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_global_product_versions_gp_ver UNIQUE (global_product_id, version_number)
);

-- 18. global_product_suggestions
CREATE TABLE IF NOT EXISTS public.global_product_suggestions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    source_listing_id UUID NULL,
    suggested_marketplace_category_id UUID NOT NULL REFERENCES public.marketplace_categories(id),
    suggested_name_en TEXT NOT NULL,
    suggested_name_ur TEXT NOT NULL,
    suggested_unit_type TEXT NOT NULL
        CONSTRAINT chk_global_product_suggestions_unit CHECK (
            suggested_unit_type IN ('kg', '500g', '250g', '100g', 'dozen', 'piece', 'bundle', 'custom')
        ),
    notes TEXT NULL,
    reference_image_path TEXT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING'
        CONSTRAINT chk_global_product_suggestions_status CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    approved_global_product_id UUID NULL REFERENCES public.global_products(id),
    reviewed_by UUID NULL REFERENCES public.user_profiles(id),
    review_notes TEXT NULL,
    reviewed_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 19. seller_listings
CREATE TABLE IF NOT EXISTS public.seller_listings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seller_id UUID NOT NULL REFERENCES public.seller_profiles(id),
    global_product_id UUID NULL REFERENCES public.global_products(id),
    acknowledged_global_version INT NULL,
    seller_category_id UUID NOT NULL,
    marketplace_category_id UUID NULL REFERENCES public.marketplace_categories(id),
    title_en TEXT NOT NULL,
    title_ur TEXT NOT NULL,
    description_en TEXT NULL,
    description_ur TEXT NULL,
    image_path TEXT NULL,
    price_pkr NUMERIC(10,2) NOT NULL
        CONSTRAINT chk_seller_listings_price CHECK (price_pkr > 0),
    unit_type TEXT NOT NULL
        CONSTRAINT chk_seller_listings_unit CHECK (
            unit_type IN ('kg', '500g', '250g', '100g', 'dozen', 'piece', 'bundle', 'custom')
        ),
    custom_unit_label TEXT NULL,
    normalized_base_unit TEXT GENERATED ALWAYS AS (
        CASE
            WHEN unit_type IN ('kg', '500g', '250g', '100g') THEN 'PER_KG'
            WHEN unit_type IN ('dozen', 'piece') THEN 'PER_PIECE'
            WHEN unit_type = 'bundle' THEN 'PER_BUNDLE'
            ELSE NULL
        END
    ) STORED,
    normalized_unit_price_pkr NUMERIC(12,4) GENERATED ALWAYS AS (
        CASE unit_type
            WHEN 'kg' THEN price_pkr
            WHEN '500g' THEN price_pkr * 2.0
            WHEN '250g' THEN price_pkr * 4.0
            WHEN '100g' THEN price_pkr * 10.0
            WHEN 'dozen' THEN price_pkr / 12.0
            WHEN 'piece' THEN price_pkr
            WHEN 'bundle' THEN price_pkr
            ELSE NULL
        END
    ) STORED,
    stock_mode TEXT NOT NULL
        CONSTRAINT chk_seller_listings_stock_mode CHECK (stock_mode IN ('NUMERICAL', 'TOGGLE')),
    stock_qty NUMERIC(10,3) NULL
        CONSTRAINT chk_seller_listings_stock_nonneg CHECK (stock_qty IS NULL OR stock_qty >= 0),
    seller_is_available BOOLEAN NOT NULL DEFAULT TRUE,
    moderation_status TEXT NOT NULL DEFAULT 'ACTIVE'
        CONSTRAINT chk_seller_listings_moderation CHECK (
            moderation_status IN ('ACTIVE', 'HIDDEN_BY_ADMIN', 'DELISTED_BY_ADMIN')
        ),
    moderation_reason TEXT NULL,
    moderated_by UUID NULL REFERENCES public.user_profiles(id),
    moderated_at TIMESTAMPTZ NULL,
    deleted_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_seller_listings_id_seller UNIQUE (id, seller_id),
    CONSTRAINT fk_seller_listings_category_seller
        FOREIGN KEY (seller_category_id, seller_id) REFERENCES public.seller_categories(id, seller_id),
    CONSTRAINT chk_seller_listings_stock_mode_qty CHECK (
        (stock_mode = 'NUMERICAL' AND stock_qty IS NOT NULL)
        OR (stock_mode = 'TOGGLE' AND stock_qty IS NULL)
    ),
    CONSTRAINT chk_seller_listings_custom_unit CHECK (
        (unit_type = 'custom' AND custom_unit_label IS NOT NULL)
        OR (unit_type <> 'custom' AND custom_unit_label IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS ix_seller_listings_storefront
    ON public.seller_listings (seller_id, seller_category_id)
    WHERE deleted_at IS NULL AND moderation_status = 'ACTIVE';

CREATE INDEX IF NOT EXISTS ix_seller_listings_global_compare
    ON public.seller_listings (global_product_id, normalized_base_unit, normalized_unit_price_pkr)
    WHERE global_product_id IS NOT NULL
      AND deleted_at IS NULL
      AND moderation_status = 'ACTIVE'
      AND seller_is_available = TRUE;

CREATE INDEX IF NOT EXISTS ix_seller_listings_search_trgm
    ON public.seller_listings
    USING GIN ((title_en || ' ' || title_ur) gin_trgm_ops)
    WHERE deleted_at IS NULL AND moderation_status = 'ACTIVE';

-- Deferred composite FK from table 18 (global_product_suggestions) to table 19 (seller_listings)
ALTER TABLE public.global_product_suggestions
    ADD CONSTRAINT fk_global_product_suggestions_source_listing
    FOREIGN KEY (source_listing_id, seller_id)
    REFERENCES public.seller_listings(id, seller_id);
