-- 010_pakistani_vegetables_catalogue.sql
-- Idempotent seed of 56 authentic Pakistani summer & winter vegetables and herbs
-- into public.global_products (+ matching v1 rows in public.global_product_versions).

-- Ensure the "Vegetables" marketplace category exists
INSERT INTO public.marketplace_categories (slug, name_en, name_ur, display_order, is_active)
VALUES ('vegetables', 'Vegetables', 'سبزیاں', 1, TRUE)
ON CONFLICT (slug) DO NOTHING;

WITH veg_cat AS (
    SELECT id FROM public.marketplace_categories WHERE slug = 'vegetables' LIMIT 1
),
seed_items(canonical_name_en, canonical_name_ur, roman_urdu_aliases, default_unit_type) AS (
    VALUES
        -- Daily staples (also in 007; idempotent WHERE NOT EXISTS)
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
        ('Carrot', 'گاجر', 'gajar', 'kg'),
        ('Green Peas', 'مٹر', 'matar mutter', 'kg'),
        ('Cucumber', 'کھیرا', 'kheera khira', 'kg'),
        ('Fresh Coriander', 'ہرا دھنیا', 'hara dhania dhaniya kothmir', 'bundle'),
        -- Summer & winter Pakistani sabzis & herbs
        ('Fresh Mint', 'پودینہ', 'podina pudina mint', 'bundle'),
        ('Bitter Gourd', 'کریلا', 'karela karaila', 'kg'),
        ('Ridge Gourd', 'توری', 'tori turai kali tori', 'kg'),
        ('Apple Gourd', 'ٹینڈا', 'tinda tinday desi tinda', 'kg'),
        ('Bottle Gourd', 'لوکی', 'lauki kaddu ghia ghiya', 'kg'),
        ('Taro Root', 'اروی', 'arvi arbi kachalu', 'kg'),
        ('Bell Pepper', 'شملہ مرچ', 'shimla mirch capsicum', '500g'),
        ('White Radish', 'مولی', 'mooli muli radish', 'kg'),
        ('Turnip', 'شلجم', 'shalgam shaljam gonglu', 'kg'),
        ('Fenugreek Leaves', 'میتھی', 'methi kasuri methi', 'bundle'),
        ('Mustard Greens', 'سرسوں کا ساگ', 'sarson saag sarson ka saag', 'bundle'),
        ('Beetroot', 'چقندر', 'chukandar chukander', 'kg'),
        ('Sweet Potato', 'شکر قندی', 'shakarkandi shakar qandi', 'kg'),
        ('Lemon', 'لیموں', 'nimbu leemu lemon', '250g'),
        ('Spring Onion', 'ہری پیاز', 'hari pyaz sabz pyaz green onion', 'bundle'),
        ('Cluster Beans', 'گوار پھلی', 'gawar phali guar phali', '500g'),
        ('Broad Beans', 'سیم پھلی', 'sem phali seem phali', '500g'),
        ('Pumpkin', 'حلوہ کدو', 'halwa kaddu petha kaddu', 'kg'),
        ('Lotus Root', 'بھیں', 'bhein bheen kamal kakri', '500g'),
        ('Orchid Tree Buds', 'کچنار', 'kachnar kachnaar', '500g'),
        ('Lettuce', 'سلاد پتا', 'salad patta lettuce', 'piece'),
        ('Broccoli', 'بروکلی', 'broccoli hari gobhi', '500g'),
        ('Sweet Corn', 'بھٹا', 'bhutta makai chhalli corn', 'piece'),
        ('Red Radish', 'لال مولی', 'lal mooli surkh mooli', 'bundle'),
        ('French Beans', 'لوبیا پھلی', 'lobia phali green beans farash bean', '500g'),
        ('Radish Pods', 'مونگرے', 'mongray moongray sungra', '500g'),
        ('Bathua Greens', 'بتھوا ساگ', 'bathua saag bathu', 'bundle'),
        ('Purslane Greens', 'کلفہ ساگ', 'kulfa saag qulfa', 'bundle'),
        ('Curry Leaves', 'کڑی پتا', 'kari patta curry patta meetha neem', '100g'),
        ('Green Garlic', 'سبز لہسن', 'sabz lehsan hara lehsan', 'bundle'),
        ('Ash Gourd', 'پیٹھا', 'petha safed kaddu', 'kg'),
        ('Round Squash', 'چپن کدو', 'chappan kaddu chapan kaddu', 'kg'),
        ('Raw Mango', 'کچا آم', 'kacha aam kairi keri ambi', 'kg'),
        ('Raw Banana', 'کچا کیلا', 'kacha kela', 'dozen'),
        ('Water Chestnut', 'سنگھاڑا', 'singhaara singhara', 'kg'),
        ('Yam', 'زمین قند', 'zameenkand jimikand suran', 'kg'),
        ('Green Chickpeas', 'چھولیا', 'cholia chholia hara chana', '500g'),
        ('Zucchini', 'توری کدو', 'zucchini vilayati tori', 'kg'),
        ('Drumstick', 'سوہانجنا', 'sohanjna sahjan moringa', '500g'),
        ('Red Onion', 'لال پیاز', 'lal pyaz surkh pyaz', 'kg'),
        ('Desi Garlic', 'دیسی لہسن', 'desi lehsan desi thoom', '250g')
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
    'Initial v1 Pakistani vegetables catalogue seed'
FROM inserted_products ip
ON CONFLICT (global_product_id, version_number) DO NOTHING;
