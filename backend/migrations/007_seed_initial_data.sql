-- 007_seed_initial_data.sql
-- Idempotent seed data: Faisalabad city, initial areas, platform_settings singleton,
-- "Vegetables" marketplace category, and 15 global vegetable products (+ v1 versions).

-- 1. Platform Settings singleton
INSERT INTO public.platform_settings (singleton_key)
VALUES ('default')
ON CONFLICT (singleton_key) DO NOTHING;

-- 2. Faisalabad City
INSERT INTO public.cities (slug, name_en, name_ur, timezone, center_lat, center_lng, is_active)
VALUES ('faisalabad', 'Faisalabad', 'فیصل آباد', 'Asia/Karachi', 31.4504, 73.1350, TRUE)
ON CONFLICT (slug) DO NOTHING;

-- 3. Faisalabad Areas
WITH fsd AS (
    SELECT id FROM public.cities WHERE slug = 'faisalabad' LIMIT 1
)
INSERT INTO public.faisalabad_areas (city_id, name_en, name_ur, centroid_lat, centroid_lng, is_active)
SELECT fsd.id, a.name_en, a.name_ur, a.centroid_lat, a.centroid_lng, TRUE
FROM fsd
CROSS JOIN (
    VALUES
        ('Peoples Colony No. 1', 'پیپلز کالونی نمبر 1', 31.4106, 73.1066),
        ('Madina Town', 'مدینہ ٹاؤن', 31.4227, 73.1180),
        ('D-Ground', 'ڈی گراؤنڈ', 31.4102, 73.1086),
        ('Gulberg', 'گلبرگ', 31.4307, 73.0931),
        ('Jinnah Colony', 'جناح کالونی', 31.4231, 73.0736),
        ('Model Town', 'ماڈل ٹاؤن', 31.4382, 73.0846),
        ('Samanabad', 'سمن آباد', 31.3963, 73.0637),
        ('Civil Lines', 'سول لائنز', 31.4201, 73.0815)
) AS a(name_en, name_ur, centroid_lat, centroid_lng)
ON CONFLICT (city_id, name_en) DO NOTHING;

-- 4. Marketplace Category: Vegetables
INSERT INTO public.marketplace_categories (slug, name_en, name_ur, display_order, is_active)
VALUES ('vegetables', 'Vegetables', 'سبزیاں', 1, TRUE)
ON CONFLICT (slug) DO NOTHING;

-- 5. ~15 Global Vegetable Products + initial v1 version rows
WITH veg_cat AS (
    SELECT id FROM public.marketplace_categories WHERE slug = 'vegetables' LIMIT 1
),
seed_items(canonical_name_en, canonical_name_ur, roman_urdu_aliases, default_unit_type) AS (
    VALUES
        ('Potato', 'آلو', 'aloo aalu batata', 'kg'),
        ('Onion', 'پیاز', 'pyaz piyaz kanda', 'kg'),
        ('Tomato', 'ٹماٹر', 'tamatar timatar', 'kg'),
        ('Garlic', 'لہسن', 'lehsan lahsan thoom', '250g'),
        ('Ginger', 'ادرک', 'adrak adrak', '250g'),
        ('Green Chili', 'سبز مرچ', 'sabz mirch hari mirch', '250g'),
        ('Spinach', 'پالک', 'palak saag', 'bundle'),
        ('Cauliflower', 'پھول گوبھی', 'phool gobhi gobi', 'kg'),
        ('Cabbage', 'بند گوبھی', 'band gobhi patta gobi', 'kg'),
        ('Okra', 'بھنڈی', 'bhindi ladyfinger', 'kg'),
        ('Eggplant', 'بینگن', 'baingan brinjal', 'kg'),
        ('Carrot', 'گاجر', 'gajar gajar', 'kg'),
        ('Green Peas', 'مٹر', 'matar mutter', 'kg'),
        ('Cucumber', 'کھیرا', 'kheera khira', 'kg'),
        ('Fresh Coriander', 'ہرا دھنیا', 'hara dhania dhaniya kothmir', 'bundle')
),
inserted_products AS (
    INSERT INTO public.global_products (
        marketplace_category_id,
        canonical_name_en,
        canonical_name_ur,
        roman_urdu_aliases,
        default_unit_type,
        current_version,
        is_active
    )
    SELECT
        veg_cat.id,
        s.canonical_name_en,
        s.canonical_name_ur,
        s.roman_urdu_aliases,
        s.default_unit_type,
        1,
        TRUE
    FROM veg_cat
    CROSS JOIN seed_items s
    WHERE NOT EXISTS (
        SELECT 1
        FROM public.global_products gp
        WHERE gp.marketplace_category_id = veg_cat.id
          AND gp.canonical_name_en = s.canonical_name_en
    )
    RETURNING id, canonical_name_en, canonical_name_ur, roman_urdu_aliases, default_unit_type, current_version
)
INSERT INTO public.global_product_versions (
    global_product_id,
    version_number,
    canonical_name_en,
    canonical_name_ur,
    roman_urdu_aliases,
    default_unit_type,
    change_summary
)
SELECT
    ip.id,
    ip.current_version,
    ip.canonical_name_en,
    ip.canonical_name_ur,
    ip.roman_urdu_aliases,
    ip.default_unit_type,
    'Initial v1 seed'
FROM inserted_products ip
ON CONFLICT (global_product_id, version_number) DO NOTHING;
