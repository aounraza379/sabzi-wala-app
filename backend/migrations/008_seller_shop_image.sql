-- =============================================================================
-- Migration 008: Seller Shop Photo (`shop_image_path`)
-- =============================================================================
-- Adds an optional `shop_image_path` column to `public.seller_profiles` so
-- sellers can upload a storefront photo to the public `shop-images` bucket.
--
-- Idempotent & compatible with `chk_seller_profiles_pii_active`:
--   - Nullable for active sellers (NULL = default storefront badge).
--   - Cleared to NULL during account anonymization (`anonymization.py`).
-- =============================================================================

ALTER TABLE public.seller_profiles
    ADD COLUMN IF NOT EXISTS shop_image_path TEXT NULL;
