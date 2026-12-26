// ignore: unused_import
import 'package:intl/intl.dart' as intl;

import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Urdu (`ur`).
class AppLocalizationsUr extends AppLocalizations {
  AppLocalizationsUr([String locale = 'ur']) : super(locale);

  @override
  String get appTitle => 'سبزی والا';

  @override
  String get appTagline => 'مقامی دکانوں سے تازہ سبزیاں';

  @override
  String get showPasswordTooltip => 'پاس ورڈ دکھائیں';

  @override
  String get hidePasswordTooltip => 'پاس ورڈ چھپائیں';

  @override
  String get signIn => 'سائن ان';

  @override
  String get signUp => 'سائن اپ';

  @override
  String get resetPassword => 'پاس ورڈ ری سیٹ کریں';

  @override
  String get signOut => 'سائن آؤٹ';

  @override
  String get continueAsGuest => 'مہمان کے طور پر جاری رکھیں';

  @override
  String get emailLabel => 'ای میل';

  @override
  String get passwordLabel => 'پاس ورڈ';

  @override
  String get fullNameLabel => 'پورا نام';

  @override
  String get forgotPassword => 'پاس ورڈ بھول گئے؟';

  @override
  String get sendResetLink => 'ری سیٹ لنک بھیجیں';

  @override
  String get resetLinkSent =>
      'پاس ورڈ ری سیٹ لنک آپ کے ای میل پر بھیج دیا گیا ہے۔';

  @override
  String get signUpSuccess =>
      'اکاؤنٹ بن گیا! براہ کرم تصدیق کے لیے اپنا ای میل چیک کریں، پھر سائن ان کریں۔';

  @override
  String get needAccount => 'اکاؤنٹ نہیں ہے؟ سائن اپ کریں';

  @override
  String get haveAccount => 'پہلے سے اکاؤنٹ ہے؟ سائن ان کریں';

  @override
  String get backToSignIn => 'سائن ان پر واپس جائیں';

  @override
  String get emailRequired => 'براہ کرم درست ای میل پتہ درج کریں۔';

  @override
  String get passwordTooShort => 'پاس ورڈ کم از کم 6 حروف کا ہونا چاہیے۔';

  @override
  String get fullNameRequired => 'براہ کرم اپنا پورا نام درج کریں۔';

  @override
  String get guestMode => 'مہمان موڈ';

  @override
  String get customerMode => 'کسٹمر موڈ';

  @override
  String get sellerMode => 'سیلر موڈ';

  @override
  String get switchMode => 'موڈ تبدیل کریں';

  @override
  String get languageLabel => 'زبان';

  @override
  String get englishLabel => 'English';

  @override
  String get urduLabel => 'اردو';

  @override
  String get guestTitle => 'سبزی والا دیکھیں';

  @override
  String get guestSubtitle =>
      'آپ مہمان کے طور پر دیکھ رہے ہیں۔ آرڈر دینے یا دکان چلانے کے لیے سائن ان کریں۔';

  @override
  String get customerHomeTitle => 'کسٹمر ہوم';

  @override
  String get customerHomeSubtitle =>
      'فیصل آباد کے تصدیق شدہ دکانداروں سے تازہ سبزیاں، آپ کے دروازے تک۔';

  @override
  String get sellerHomeTitle => 'سیلر ڈیش بورڈ';

  @override
  String get sellerHomeSubtitle =>
      'آپ کی تصدیق شدہ دکان فعال ہے۔ مصنوعات، دستیابی اور آرڈرز کا انتظام کریں۔';

  @override
  String get sellerOnboardingTitle => 'سیلر بنیں';

  @override
  String get sellerOnboardingSubtitle =>
      'آپ کی ابھی کوئی سیلر دکان نہیں ہے۔ فروخت شروع کرنے کے لیے آن بورڈنگ مکمل کریں۔';

  @override
  String get sellerStartOnboarding => 'سیلر آن بورڈنگ شروع کریں';

  @override
  String get sellerPendingTitle => 'تصدیق زیر التوا';

  @override
  String get sellerPendingSubtitle =>
      'آپ کی سیلر درخواست ہماری ٹیم کے زیر جائزہ ہے۔';

  @override
  String get sellerOnHoldTitle => 'سیلر اکاؤنٹ ہولڈ پر ہے';

  @override
  String get sellerOnHoldSubtitle =>
      'آپ کی سیلر دکان فی الحال ہولڈ پر ہے۔ تفصیلات کے لیے سپورٹ سے رابطہ کریں۔';

  @override
  String get sellerSuspendedTitle => 'سیلر اکاؤنٹ معطل';

  @override
  String get sellerSuspendedSubtitle =>
      'آپ کی سیلر دکان معطل کر دی گئی ہے اور آرڈر قبول نہیں کر سکتی۔';

  @override
  String get restrictedBannerTitle => 'اکاؤنٹ محدود ہے';

  @override
  String get restrictedBannerMessage =>
      'آپ کا اکاؤنٹ فی الحال آرڈر دینے یا مکمل کرنے سے محدود ہے۔';

  @override
  String restrictedUntilMessage(String date) {
    return 'پابندی کی مدت: $date';
  }

  @override
  String get bannedTitle => 'اکاؤنٹ پر پابندی';

  @override
  String get bannedMessage =>
      'آپ کے اکاؤنٹ پر مستقل پابندی لگا دی گئی ہے اور آپ سبزی والا استعمال نہیں کر سکتے۔';

  @override
  String get anonymizedTitle => 'اکاؤنٹ حذف کر دیا گیا';

  @override
  String get anonymizedMessage =>
      'یہ اکاؤنٹ حذف کر دیا گیا ہے اور اب فعال نہیں ہے۔';

  @override
  String get adminOnlyTitle => 'ایڈمن ویب ڈیش بورڈ درکار ہے';

  @override
  String get adminOnlyMessage =>
      'ایڈمنسٹریٹر اکاؤنٹس موبائل ایپ استعمال نہیں کر سکتے۔ براہ کرم سبزی والا ایڈمن ویب ڈیش بورڈ پر سائن ان کریں۔';

  @override
  String get loadingSession => 'آپ کا سیشن لوڈ ہو رہا ہے...';

  @override
  String get unexpectedError => 'کچھ غلط ہو گیا۔ براہ کرم دوبارہ کوشش کریں۔';

  @override
  String get discoverTab => 'تلاش کریں';

  @override
  String get cartTab => 'کارٹ';

  @override
  String get ordersTab => 'آرڈرز';

  @override
  String get cityLabel => 'شہر';

  @override
  String get areaLabel => 'علاقہ';

  @override
  String get allAreasLabel => 'تمام علاقے';

  @override
  String get deliveryLabel => 'ڈیلیوری';

  @override
  String get pickupLabel => 'پک اپ';

  @override
  String get cityWideLabel => 'پورا شہر';

  @override
  String get searchHint => 'دکان، سبزی، آلو، پیاز تلاش کریں...';

  @override
  String get manualLocationButton => 'مقام درج کریں';

  @override
  String get latitudeLabel => 'عرض البلد (Lat)';

  @override
  String get longitudeLabel => 'طول البلد (Lng)';

  @override
  String get snapLocationButton => 'مقام سیٹ کریں';

  @override
  String snappedToArea(String area) {
    return 'علاقہ منتخب: $area';
  }

  @override
  String get outsideThreshold => 'ڈیلیوری حد سے باہر';

  @override
  String get openBadge => 'کھلا ہے';

  @override
  String get closedBadge => 'بند ہے';

  @override
  String get temporarilyClosedBadge => 'عارضی طور پر بند';

  @override
  String kmAway(String km) {
    return '$km کلومیٹر';
  }

  @override
  String deliveryFeeLabel(String fee) {
    return 'ڈیلیوری فیس: $fee';
  }

  @override
  String get freeLabel => 'مفت';

  @override
  String minOrderLabel(String amount) {
    return 'کم از کم آرڈر: $amount';
  }

  @override
  String get noShopsFound => 'آپ کے مقام کے لیے کوئی دکان نہیں ملی۔';

  @override
  String get shopsSectionTitle => 'دکانیں';

  @override
  String get productsSectionTitle => 'اشیاء';

  @override
  String get comparePricesButton => 'قیمتوں کا موازنہ';

  @override
  String get listingsTab => 'اشیاء';

  @override
  String get reviewsTab => 'جائزے';

  @override
  String get addToCartButton => 'شامل کریں';

  @override
  String get addedToCart => 'کارٹ میں شامل ہو گیا';

  @override
  String get outOfStockBadge => 'دستیاب نہیں';

  @override
  String limitedStockLabel(String qty) {
    return 'اسٹاک: $qty';
  }

  @override
  String get noListingsFound => 'اس دکان میں کوئی چیز دستیاب نہیں۔';

  @override
  String get noReviewsFound => 'ابھی تک کوئی جائزہ نہیں۔';

  @override
  String get priceCompareTitle => 'قیمتوں کا موازنہ';

  @override
  String perUnitLabel(String price, String unit) {
    return '$price / $unit';
  }

  @override
  String get cartTitle => 'آپ کا کارٹ';

  @override
  String get emptyCartTitle => 'آپ کا کارٹ خالی ہے';

  @override
  String get emptyCartSubtitle =>
      'شروع کرنے کے لیے قریبی دکانوں سے تازہ سبزیاں شامل کریں۔';

  @override
  String get clearCartButton => 'کارٹ خالی کریں';

  @override
  String get sellerSwitchTitle => 'دکان تبدیل کریں؟';

  @override
  String get sellerSwitchMessage =>
      'آپ کے کارٹ میں دوسری دکان کی اشیاء موجود ہیں۔ کیا آپ کارٹ تبدیل کرنا چاہتے ہیں؟';

  @override
  String get switchSellerConfirm => 'کارٹ تبدیل کریں';

  @override
  String get cancelButton => 'منسوخ کریں';

  @override
  String get guestCheckoutPrompt =>
      'کارٹ محفوظ کرنے اور کیش آن ڈیلیوری آرڈر دینے کے لیے سائن ان کریں۔';

  @override
  String get signInToCheckout => 'چیک آؤٹ کے لیے سائن ان کریں';

  @override
  String get proceedToCheckout => 'چیک آؤٹ پر جائیں';

  @override
  String get subtotalLabel => 'اشیاء کا کل';

  @override
  String get platformFeeLabel => 'پلیٹ فارم فیس';

  @override
  String get estimatedTotalLabel => 'اندازاً کل رقم';

  @override
  String get minOrderNotMet => 'کم از کم آرڈر کی رقم پوری نہیں ہوئی۔';

  @override
  String get unavailableItemsInCart =>
      'کارٹ میں کچھ اشیاء فی الحال دستیاب نہیں ہیں۔';

  @override
  String get cartMergeWarningsTitle => 'سائن ان کے بعد کارٹ اپ ڈیٹ ہو گیا';

  @override
  String get checkoutTitle => 'چیک آؤٹ (کیش آن ڈیلیوری)';

  @override
  String get deliveryAddressTitle => 'ڈیلیوری کا پتہ';

  @override
  String get addAddressButton => 'پتہ شامل کریں';

  @override
  String get addressLabelField => 'عنوان (مثلاً گھر)';

  @override
  String get streetAddressField => 'گلی / مکان کا پتہ';

  @override
  String get landmarkField => 'قریبی مشہور جگہ (اختیاری)';

  @override
  String get landmarkHint => 'مثلاً ڈی گراؤنڈ پارک یا جامع مسجد کے قریب';

  @override
  String get saveAddressButton => 'پتہ محفوظ کریں';

  @override
  String get editAddressButton => 'پتہ تبدیل کریں';

  @override
  String get deleteAddressButton => 'پتہ حذف کریں';

  @override
  String get deleteAddressConfirmTitle => 'کیا یہ پتہ حذف کریں؟';

  @override
  String get deleteAddressConfirmBody =>
      'یہ محفوظ شدہ پتہ آپ کے اکاؤنٹ سے ہٹا دیا جائے گا۔';

  @override
  String get addressSavedSuccess => 'پتہ محفوظ ہو گیا۔';

  @override
  String get addressDeletedSuccess => 'پتہ حذف ہو گیا۔';

  @override
  String get contactPhoneLabel => 'رابطہ نمبر (پاکستان)';

  @override
  String get phoneHint => '03001234567 یا +923001234567';

  @override
  String get invalidPhoneError =>
      'درست پاکستانی موبائل نمبر درج کریں (مثلاً 03001234567)';

  @override
  String get unavailablePrefTitle => 'اگر کوئی چیز دستیاب نہ ہو';

  @override
  String get prefAskMeFirst => 'پہلے مجھ سے پوچھیں';

  @override
  String get prefRemoveRest => 'وہ ہٹا دیں اور باقی بھیجیں';

  @override
  String get prefCancelOrder => 'پورا آرڈر منسوخ کریں';

  @override
  String get codSummaryTitle => 'کیش آن ڈیلیوری خلاصہ';

  @override
  String get placeOrderButton => 'کیش آن ڈیلیوری آرڈر دیں';

  @override
  String get orderPlacedSuccess => 'آرڈر کامیابی سے دے دیا گیا!';

  @override
  String get selectAddressError =>
      'براہ کرم ڈیلیوری کا پتہ منتخب یا شامل کریں۔';

  @override
  String get activeOrdersTab => 'فعال';

  @override
  String get orderHistoryTab => 'تاریخ';

  @override
  String get noOrdersFound => 'کوئی آرڈر نہیں ملا۔';

  @override
  String get orderStatusLabel => 'آرڈر';

  @override
  String get paymentStatusLabel => 'ادائیگی';

  @override
  String get deliveryStatusLabel => 'ڈیلیوری';

  @override
  String get orderItemsTitle => 'آرڈر کی اشیاء';

  @override
  String get statusTimelineTitle => 'اسٹیٹس ٹائم لائن';

  @override
  String get maskedPhoneNotice => 'فعال ترسیل تک رابطہ نمبر پوشیدہ ہے';

  @override
  String get cancelOrderButton => 'آرڈر منسوخ کریں';

  @override
  String get confirmCancelTitle => 'آرڈر منسوخ کریں؟';

  @override
  String get cancelNoteHint => 'وجہ (اختیاری)';

  @override
  String get confirmReceivedButton => 'وصولی کی تصدیق کریں';

  @override
  String get proposalPendingTitle => 'دکاندار کی تبدیلی کی تجویز (OP-05)';

  @override
  String get approveProposalButton => 'منظور کریں';

  @override
  String get rejectProposalButton => 'مسترد کریں';

  @override
  String get pickupCodeLabel => 'پک اپ کوڈ';

  @override
  String get sellerTabOrders => 'آرڈرز';

  @override
  String get sellerTabCatalogue => 'کیٹلاگ';

  @override
  String get sellerTabSetup => 'دکان کی سیٹنگز';

  @override
  String get sellerAdditionalDocsTitle => 'تصدیق زیر التوا';

  @override
  String get sellerAdditionalDocsSubtitle =>
      'آپ کی دکان کی درخواست کا جائزہ لیا جا رہا ہے۔ ضرورت ہو تو اضافی دستاویزات اپ لوڈ کریں۔';

  @override
  String get sellerSubmitAdditionalDocs => 'اضافی دستاویزات جمع کرائیں';

  @override
  String get sellerCityLabel => 'شہر';

  @override
  String get sellerAreaLabel => 'علاقہ';

  @override
  String get sellerShopNameEnLabel => 'دکان کا نام (انگریزی)';

  @override
  String get sellerShopNameUrLabel => 'دکان کا نام (اردو)';

  @override
  String get sellerOwnerNameLabel => 'مالک کا پورا نام';

  @override
  String get sellerContactPhoneLabel => 'رابطہ فون نمبر';

  @override
  String get sellerShopAddressLabel => 'دکان کا پتہ';

  @override
  String get sellerLatLabel => 'عرض البلد';

  @override
  String get sellerLngLabel => 'طول البلد';

  @override
  String get sellerPickupEnabled => 'پک اپ دستیاب';

  @override
  String get sellerDeliveryEnabled => 'ڈلیوری دستیاب';

  @override
  String get sellerMaxRadiusLabel => 'زیادہ سے زیادہ ڈلیوری فاصلہ (کلومیٹر)';

  @override
  String get sellerDefaultDeliveryFeeLabel => 'ڈیفالٹ ڈلیوری فیس (روپے)';

  @override
  String get sellerMinOrderAmountLabel => 'کم از کم آرڈر رقم (روپے)';

  @override
  String get sellerRequestReasonLabel => 'نوٹس / درخواست کی وجہ (اختیاری)';

  @override
  String get sellerUploadDocument => 'دستاویز شامل کریں';

  @override
  String get sellerDocTypeLabel => 'دستاویز کی قسم';

  @override
  String sellerUploadedDocsCount(int count) {
    return '$count دستاویزات اپ لوڈ ہو گئیں';
  }

  @override
  String get sellerSubmitOnboarding => 'دکان کی درخواست جمع کرائیں';

  @override
  String get sellerOnboardingSubmitted =>
      'درخواست جمع ہو گئی! تصدیق زیر التوا ہے۔';

  @override
  String get sellerAdditionalDocsSubmitted => 'اضافی دستاویزات جمع ہو گئیں۔';

  @override
  String get sellerNeedAtLeastOneDoc =>
      'براہ کرم کم از کم ایک تصدیقی دستاویز اپ لوڈ کریں۔';

  @override
  String get sellerSaveProfile => 'پروفائل محفوظ کریں';

  @override
  String get sellerProfileSaved => 'دکان کی پروفائل محفوظ ہو گئی۔';

  @override
  String get sellerAvailabilityTitle => 'دکان کی دستیابی';

  @override
  String get sellerManuallyOpen => 'دکان دستی طور پر کھلی ہے';

  @override
  String get sellerTempClosedUntilLabel => 'عارضی بندش کی وجہ';

  @override
  String get sellerCloseFor2Hours => 'عارضی بندش (2 گھنٹے)';

  @override
  String get sellerClearTempClose => 'ابھی دوبارہ کھولیں';

  @override
  String get sellerVacationStartLabel => 'چھٹی کی شروعات (YYYY-MM-DD)';

  @override
  String get sellerVacationEndLabel => 'چھٹی کا اختتام (YYYY-MM-DD)';

  @override
  String get sellerSaveAvailability => 'دستیابی محفوظ کریں';

  @override
  String get sellerOpeningHoursTitle => 'کھلنے کے اوقات';

  @override
  String get sellerSaveOpeningHours => 'اوقات محفوظ کریں';

  @override
  String get sellerAddSlot => 'وقت شامل کریں';

  @override
  String get sellerServiceAreasTitle => 'سروس ایریاز';

  @override
  String get sellerSaveServiceAreas => 'سروس ایریاز محفوظ کریں';

  @override
  String get sellerFeeOverrideLabel => 'مخصوص فیس (روپے)';

  @override
  String get sellerCategoriesTitle => 'دکان کی کیٹیگریز';

  @override
  String get sellerAddCategory => 'کیٹیگری شامل کریں';

  @override
  String get sellerCategoryNameEn => 'کیٹیگری کا نام (انگریزی)';

  @override
  String get sellerCategoryNameUr => 'کیٹیگری کا نام (اردو)';

  @override
  String get sellerGlobalProductsTitle => 'عالمی مصنوعات کی فہرست';

  @override
  String get sellerSearchGlobalProducts => 'عالمی مصنوعات تلاش کریں...';

  @override
  String get sellerImportProduct => 'درآمد کریں';

  @override
  String get sellerSuggestGlobalProduct => 'نئی مصنوعات تجویز کریں';

  @override
  String get sellerListingsTitle => 'میری مصنوعات';

  @override
  String get sellerAddListing => 'نئی مصنوعات شامل کریں';

  @override
  String get sellerTitleEnLabel => 'آئٹم کا نام';

  @override
  String get sellerTitleUrLabel => 'اردو نام (اختیاری)';

  @override
  String get sellerPricePkrLabel => 'قیمت (روپے)';

  @override
  String get sellerUnitTypeLabel => 'یونٹ';

  @override
  String get sellerCustomUnitLabel => 'کسٹم یونٹ';

  @override
  String get sellerStockModeLabel => 'اسٹاک موڈ';

  @override
  String get stockModeCountLabel => 'اسٹاک گنتی (مثلاً 50 کلو)';

  @override
  String get stockModeToggleLabel => 'صرف دستیاب / ختم';

  @override
  String stockLeftLabel(String qty, String unit) {
    return '$qty $unit باقی';
  }

  @override
  String get inStockBadge => 'دستیاب ہے';

  @override
  String get outOfStockStatusBadge => 'اسٹاک ختم';

  @override
  String get sellerStockQtyLabel => 'اسٹاک کی مقدار';

  @override
  String get sellerAvailableToggle => 'فروخت کے لیے دستیاب';

  @override
  String get sellerAcknowledgeUpdate => 'عالمی اپ ڈیٹ قبول کریں';

  @override
  String get sellerUnresolvedReservationsTitle =>
      'اسٹاک موڈ تبدیل نہیں ہو سکتا';

  @override
  String get sellerUnresolvedReservationsBody =>
      'اس آئٹم پر فعال آرڈرز موجود ہیں۔ اسٹاک موڈ تبدیل کرنے سے پہلے زیر التوا آرڈرز مکمل کریں۔';

  @override
  String get sellerOrderTabNew => 'نئے';

  @override
  String get sellerOrderTabPreparing => 'تیاری';

  @override
  String get sellerOrderTabDispatchReady => 'تیار / روانہ';

  @override
  String get sellerOrderTabCompleted => 'مکمل';

  @override
  String get sellerOrderTabCancelled => 'منسوخ';

  @override
  String get sellerNoOrdersInTab => 'اس ٹیب میں کوئی آرڈر نہیں۔';

  @override
  String get sellerAcceptOrder => 'آرڈر قبول کریں';

  @override
  String get sellerRejectOrder => 'آرڈر مسترد کریں';

  @override
  String get sellerEtaMinutesLabel => 'متوقع وقت (منٹ، اختیاری)';

  @override
  String get sellerRejectReasonLabel => 'مسترد کرنے کی وجہ';

  @override
  String get sellerStartPreparing => 'تیاری شروع کریں';

  @override
  String get sellerReadyForPickup => 'پک اپ کے لیے تیار';

  @override
  String get sellerDispatchOrder => 'آرڈر روانہ کریں';

  @override
  String get sellerRevisedEtaLabel => 'نیا متوقع وقت (منٹ، اختیاری)';

  @override
  String get sellerPrepCancelRespondTitle => 'کسٹمر کی منسوخی کی درخواست';

  @override
  String get sellerAcceptCancel => 'منسوخی قبول کریں';

  @override
  String get sellerRejectCancel => 'منسوخی مسترد کریں';

  @override
  String get sellerEmergencyCancel => 'ہنگامی منسوخی';

  @override
  String get sellerUnavailableItems => 'عدم دستیابی کی اطلاع دیں';

  @override
  String get sellerHandoverSectionTitle => 'حوالگی اور کیش آن ڈلیوری چیک';

  @override
  String get sellerCashReceivedLabel => 'نقد رقم وصول ہوئی';

  @override
  String get sellerCollectedCashLabel => 'وصول شدہ رقم (روپے)';

  @override
  String get sellerDiscrepancyNoteLabel =>
      'فرق کی وضاحت (اگر رقم کم یا زیادہ ہو)';

  @override
  String get sellerConfirmHandover => 'حوالگی مکمل کریں';

  @override
  String get sellerFailedHandover => 'ناکام حوالگی رپورٹ کریں';

  @override
  String get sellerFailedReasonLabel => 'ناکامی کی وجہ';

  @override
  String get sellerRestoreStockToggle => 'اسٹاک واپس شامل کریں';

  @override
  String get sellerNoteLabel => 'نوٹ';

  @override
  String get commonCancel => 'منسوخ کریں';

  @override
  String get commonSave => 'محفوظ کریں';

  @override
  String get commonClose => 'بند کریں';

  @override
  String get commonFieldRequired => 'ضروری ہے';

  @override
  String get disputesSectionTitle => 'شکایات اور مسائل';

  @override
  String get issueWindowActiveNotice => '2 گھنٹے کی شکایت ونڈو فعال ہے';

  @override
  String get issueWindowExpiredNotice => 'شکایت کا وقت ختم ہو چکا ہے';

  @override
  String get fileComplaintButton => 'شکایت درج کریں';

  @override
  String get complaintTypeLabel => 'شکایت کی قسم';

  @override
  String get complaintDescriptionLabel => 'مسئلے کی تفصیل لکھیں';

  @override
  String get submitComplaintButton => 'شکایت جمع کرائیں';

  @override
  String get complaintFiledTitle => 'شکایت درج ہو گئی';

  @override
  String get complaintOpenNotice => 'اس آرڈر پر ایک شکایت کھلی ہے۔';

  @override
  String get reportCodDiscrepancyButton => 'کیش فرق رپورٹ کریں';

  @override
  String get claimedCashLabel => 'ادا شدہ رقم (روپے)';

  @override
  String get codDiscrepancyDescriptionLabel => 'رقم کے فرق کی وضاحت کریں';

  @override
  String get submitCodDiscrepancyButton => 'فرق جمع کرائیں';

  @override
  String get codDiscrepancyTitle => 'کیش آن ڈلیوری فرق';

  @override
  String get addCustomerNoteButton => 'کسٹمر نوٹ شامل کریں';

  @override
  String get customerNoteLabel => 'آپ کا نوٹ';

  @override
  String get submitCustomerNoteButton => 'نوٹ جمع کرائیں';

  @override
  String get evidenceAttachButton =>
      'ثبوت منسلک کریں (زیادہ سے زیادہ 5 ایم بی)';

  @override
  String evidenceAttachedCount(int count) {
    return '$count ثبوت کی فائل(یں) منسلک ہیں';
  }

  @override
  String get evidencePreviewButton => 'دیکھیں';

  @override
  String get evidenceDeleteButton => 'حذف کریں';

  @override
  String get evidencePreviewDialogTitle => 'ثبوت کا پیش نظارہ';

  @override
  String get evidencePreviewReadyNotice =>
      'محفوظ لنک تیار ہے (5 منٹ میں ختم ہوگا)';

  @override
  String get evidenceFileTooLargeError => 'فائل 5 ایم بی کی حد سے بڑی ہے۔';

  @override
  String get evidenceUnsupportedTypeError =>
      'صرف JPEG، PNG، WebP یا PDF فائلیں قابل قبول ہیں۔';

  @override
  String evidenceItemLabel(int index, String mimeType, int sizeKb) {
    return 'ثبوت #$index ($mimeType، $sizeKb کے بی)';
  }

  @override
  String get verifiedReviewTitle => 'تصدیق شدہ جائزہ لکھیں';

  @override
  String get reviewRatingLabel => 'ریٹنگ (1 سے 5 ستارے)';

  @override
  String get reviewCommentLabel => 'تبصرہ (اختیاری)';

  @override
  String get submitReviewButton => 'جائزہ جمع کرائیں';

  @override
  String get reviewSubmittedNotice =>
      'شکریہ! آپ کا تصدیق شدہ جائزہ جمع ہو گیا ہے۔';

  @override
  String get reviewBlockedByComplaintNotice =>
      'شکایت کھلی ہونے کی وجہ سے جائزہ عارضی طور پر بند ہے۔';

  @override
  String get sellerComplaintSectionTitle => 'شکایت اور تنازع کی صورتحال';

  @override
  String get sellerRespondComplaintButton => 'شکایت کا جواب دیں';

  @override
  String get sellerComplaintIdLabel => 'شکایت آئی ڈی';

  @override
  String get sellerComplaintResponseLabel => 'آپ کا جواب';

  @override
  String get sellerSubmitResponseButton => 'جواب جمع کرائیں';

  @override
  String get sellerResponseSubmittedNotice => 'سیلر کا جواب جمع ہو گیا ہے۔';

  @override
  String get notificationsTitle => 'اطلاعات';

  @override
  String get notificationsEmpty => 'ابھی تک کوئی اطلاع نہیں ہے۔';

  @override
  String get notificationsMarkAllRead => 'سب پڑھا ہوا نشان زد کریں';

  @override
  String get notificationsLoadMore => 'مزید لوڈ کریں';

  @override
  String get notificationsCustomerRole => 'کسٹمر';

  @override
  String get notificationsSellerRole => 'سیلر';

  @override
  String get notificationsTooltip => 'اطلاعات';

  @override
  String get choosePhotoSourceTitle => 'تصویر کا ذریعہ منتخب کریں';

  @override
  String get takePhotoCamera => 'کیمرہ سے تصویر لیں';

  @override
  String get chooseFromGallery => 'گیلری سے منتخب کریں';

  @override
  String get docTypeShopfront => 'دکان کی تصویر (تجویز کردہ)';

  @override
  String get docTypeUtilityBill => 'دکان کا یوٹیلیٹی بل';

  @override
  String get docTypeCnicFront => 'شناختی کارڈ سامنے (اختیاری)';

  @override
  String get docTypeCnicBack => 'شناختی کارڈ پیچھے (اختیاری)';

  @override
  String get docTypeOther => 'دیگر دستاویز';

  @override
  String get shopAddressTooShortError =>
      'براہ کرم دکان کا مکمل پتہ درج کریں (کم از کم 5 حروف)۔';

  @override
  String get sellerDispatchConfirmBody =>
      'کیا آپ اس آرڈر کو ڈلیوری کے لیے روانہ کرنے کی تصدیق کرتے ہیں؟';

  @override
  String get profileMenuTitle => 'میری پروفائل';

  @override
  String get profileTitle => 'پروفائل اور سیٹنگز';

  @override
  String get profileSavedSuccess => 'پروفائل اپ ڈیٹ ہو گئی۔';

  @override
  String get savedAddressesTitle => 'محفوظ پتے';

  @override
  String get noSavedAddresses => 'ابھی تک کوئی پتہ محفوظ نہیں ہے۔';

  @override
  String get helpSupportMenuTitle => 'مدد اور سپورٹ';

  @override
  String get helpSupportTitle => 'مدد اور سپورٹ';

  @override
  String get helpFaq1Q => 'میں اپنے آرڈر کی ادائیگی کیسے کروں؟';

  @override
  String get helpFaq1A =>
      'سبزی والا پر تمام آرڈرز کیش آن ڈلیوری (COD) ہیں۔ تازہ سبزیاں وصول کرتے وقت نقد ادائیگی کریں۔';

  @override
  String get helpFaq2Q => 'اگر کوئی چیز خراب یا کم ہو تو کیا کروں؟';

  @override
  String get helpFaq2A =>
      'ڈیلیوری کے 2 گھنٹے کے اندر اپنا آرڈر کھولیں اور شکایت یا کیش فرق رپورٹ کریں۔ ہماری ٹیم فوری جائزہ لے گی۔';

  @override
  String get helpFaq3Q => 'میں تصدیق شدہ سیلر کیسے بنوں؟';

  @override
  String get helpFaq3A =>
      'مینو سے سیلر موڈ پر جائیں، اپنی دکان کی تفصیلات درج کریں اور دکان کی واضح تصویر اپ لوڈ کریں۔';

  @override
  String get helpSupportContactTitle => 'سپورٹ سے رابطہ کریں';

  @override
  String get helpSupportContactBody =>
      'فون / واٹس ایپ: +92 300 0000000\nای میل: support@sabziwala.pk\nاوقات: صبح 8:00 تا رات 10:00 بجے';

  @override
  String get themeSectionTitle => 'تھیم';

  @override
  String get themeSystemOption => 'سسٹم';

  @override
  String get themeLightOption => 'لائٹ';

  @override
  String get themeDarkOption => 'ڈارک';

  @override
  String get codPickupOnlyTitle => 'صرف پک اپ اکاؤنٹ';

  @override
  String codPickupOnlyBody(int count) {
    return 'حالیہ $count مسترد شدہ ڈیلیوریز کی وجہ سے ڈیلیوری عارضی طور پر بند ہے۔ یہ آرڈر دینے کے لیے پک اپ پر سوئچ کریں۔';
  }

  @override
  String get switchToPickupButton => 'پک اپ پر سوئچ کریں';

  @override
  String get codCapExceededTitle => 'کیش آن ڈلیوری حد سے تجاوز';

  @override
  String codCapExceededBody(String maxCod, String total) {
    return 'آپ کی موجودہ COD حد $maxCod ہے جبکہ اس آرڈر کا کل $total ہے۔ براہ کرم آئٹمز کم کریں۔';
  }

  @override
  String buyerTrustTrusted(int orders) {
    return 'قابل اعتماد خریدار • $orders آرڈرز';
  }

  @override
  String get buyerTrustNew => 'نیا خریدار — تصدیق کے لیے کال کریں';

  @override
  String buyerTrustWatchlist(int strikes) {
    return '$strikes حالیہ انکار';
  }

  @override
  String get buyerTrustPickupOnly => 'صرف پک اپ خریدار';

  @override
  String get codTrustCardTitle => 'کیش آن ڈلیوری اعتماد اور حد';

  @override
  String get codTrustTierNew => 'نیا';

  @override
  String get codTrustTierTrusted => 'قابل اعتماد';

  @override
  String get codTrustTierWatchlist => 'واچ لسٹ';

  @override
  String get codTrustTierPickupOnly => 'صرف پک اپ';

  @override
  String get codTrustCompletedOrdersLabel => 'مکمل آرڈرز';

  @override
  String get codTrustStrikesLabel => '30 دن کے اسٹرائیکس';

  @override
  String get codTrustLimitLabel => 'COD آرڈر کی حد';

  @override
  String codLimitPillLabel(String limit) {
    return 'COD حد: $limit';
  }

  @override
  String get codConfirmDialogTitle => 'کیش آن ڈلیوری آرڈر کی تصدیق کریں';

  @override
  String codConfirmTotalEn(String total) {
    return 'Order total: $total (Cash on Delivery)';
  }

  @override
  String get codConfirmPolicyEn =>
      'Fresh produce is packed on demand. Refusing COD at the doorstep adds a strike: 2 strikes = Pickup Only, 3 strikes = 7-day restriction.';

  @override
  String codConfirmTotalUr(String total) {
    return 'آرڈر کا کل: $total (کیش آن ڈلیوری)';
  }

  @override
  String get codConfirmPolicyUr =>
      'تازہ سبزیاں آرڈر پر پیک کی جاتی ہیں۔ دروازے پر کیش آن ڈلیوری سے انکار پر اسٹرائیک لگتا ہے: 2 اسٹرائیکس = صرف پک اپ، 3 اسٹرائیکس = 7 دن کی پابندی۔';

  @override
  String get codConfirmButton => 'آرڈر کی تصدیق کریں';
}
