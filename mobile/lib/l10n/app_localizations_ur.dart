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
      'فیصل آباد کے قریبی دکانداروں سے تازہ سبزیاں — اگلے مرحلے میں دستیاب ہوں گی۔';

  @override
  String get sellerHomeTitle => 'سیلر ڈیش بورڈ';

  @override
  String get sellerHomeSubtitle =>
      'آپ کی تصدیق شدہ دکان فعال ہے۔ کیٹلاگ اور آرڈر ٹولز جلد آ رہے ہیں۔';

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
  String get landmarkField => 'قریبی نشانی (اختیاری)';

  @override
  String get saveAddressButton => 'پتہ محفوظ کریں';

  @override
  String get contactPhoneLabel => 'رابطہ نمبر (پاکستان)';

  @override
  String get phoneHint => '03001234567 یا +923001234567';

  @override
  String get invalidPhoneError =>
      'درست پاکستانی موبائل نمبر درج کریں (03XXXXXXXXX یا +923XXXXXXXXX)۔';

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
}
