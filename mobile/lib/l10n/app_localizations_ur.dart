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
}
