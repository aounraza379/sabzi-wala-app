import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_en.dart';
import 'app_localizations_ur.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'l10n/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
    : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations)!;
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
        delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[
    Locale('en'),
    Locale('ur'),
  ];

  /// No description provided for @appTitle.
  ///
  /// In en, this message translates to:
  /// **'Sabzi Wala'**
  String get appTitle;

  /// No description provided for @signIn.
  ///
  /// In en, this message translates to:
  /// **'Sign In'**
  String get signIn;

  /// No description provided for @signUp.
  ///
  /// In en, this message translates to:
  /// **'Sign Up'**
  String get signUp;

  /// No description provided for @resetPassword.
  ///
  /// In en, this message translates to:
  /// **'Reset Password'**
  String get resetPassword;

  /// No description provided for @signOut.
  ///
  /// In en, this message translates to:
  /// **'Sign Out'**
  String get signOut;

  /// No description provided for @continueAsGuest.
  ///
  /// In en, this message translates to:
  /// **'Continue as Guest'**
  String get continueAsGuest;

  /// No description provided for @emailLabel.
  ///
  /// In en, this message translates to:
  /// **'Email'**
  String get emailLabel;

  /// No description provided for @passwordLabel.
  ///
  /// In en, this message translates to:
  /// **'Password'**
  String get passwordLabel;

  /// No description provided for @fullNameLabel.
  ///
  /// In en, this message translates to:
  /// **'Full Name'**
  String get fullNameLabel;

  /// No description provided for @forgotPassword.
  ///
  /// In en, this message translates to:
  /// **'Forgot Password?'**
  String get forgotPassword;

  /// No description provided for @sendResetLink.
  ///
  /// In en, this message translates to:
  /// **'Send Reset Link'**
  String get sendResetLink;

  /// No description provided for @resetLinkSent.
  ///
  /// In en, this message translates to:
  /// **'Password reset link sent to your email.'**
  String get resetLinkSent;

  /// No description provided for @signUpSuccess.
  ///
  /// In en, this message translates to:
  /// **'Account created! Please check your email to confirm, then sign in.'**
  String get signUpSuccess;

  /// No description provided for @needAccount.
  ///
  /// In en, this message translates to:
  /// **'Don\'t have an account? Sign Up'**
  String get needAccount;

  /// No description provided for @haveAccount.
  ///
  /// In en, this message translates to:
  /// **'Already have an account? Sign In'**
  String get haveAccount;

  /// No description provided for @backToSignIn.
  ///
  /// In en, this message translates to:
  /// **'Back to Sign In'**
  String get backToSignIn;

  /// No description provided for @emailRequired.
  ///
  /// In en, this message translates to:
  /// **'Please enter a valid email address.'**
  String get emailRequired;

  /// No description provided for @passwordTooShort.
  ///
  /// In en, this message translates to:
  /// **'Password must be at least 6 characters.'**
  String get passwordTooShort;

  /// No description provided for @fullNameRequired.
  ///
  /// In en, this message translates to:
  /// **'Please enter your full name.'**
  String get fullNameRequired;

  /// No description provided for @guestMode.
  ///
  /// In en, this message translates to:
  /// **'Guest Mode'**
  String get guestMode;

  /// No description provided for @customerMode.
  ///
  /// In en, this message translates to:
  /// **'Customer Mode'**
  String get customerMode;

  /// No description provided for @sellerMode.
  ///
  /// In en, this message translates to:
  /// **'Seller Mode'**
  String get sellerMode;

  /// No description provided for @switchMode.
  ///
  /// In en, this message translates to:
  /// **'Switch Mode'**
  String get switchMode;

  /// No description provided for @languageLabel.
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get languageLabel;

  /// No description provided for @englishLabel.
  ///
  /// In en, this message translates to:
  /// **'English'**
  String get englishLabel;

  /// No description provided for @urduLabel.
  ///
  /// In en, this message translates to:
  /// **'اردو'**
  String get urduLabel;

  /// No description provided for @guestTitle.
  ///
  /// In en, this message translates to:
  /// **'Browse Sabzi Wala'**
  String get guestTitle;

  /// No description provided for @guestSubtitle.
  ///
  /// In en, this message translates to:
  /// **'You are browsing as a guest. Sign in to place orders or manage a shop.'**
  String get guestSubtitle;

  /// No description provided for @customerHomeTitle.
  ///
  /// In en, this message translates to:
  /// **'Customer Home'**
  String get customerHomeTitle;

  /// No description provided for @customerHomeSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Fresh vegetables from nearby Faisalabad sellers — coming in the next milestone.'**
  String get customerHomeSubtitle;

  /// No description provided for @sellerHomeTitle.
  ///
  /// In en, this message translates to:
  /// **'Seller Dashboard'**
  String get sellerHomeTitle;

  /// No description provided for @sellerHomeSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your verified shop is active. Catalogue and order tools are coming soon.'**
  String get sellerHomeSubtitle;

  /// No description provided for @sellerOnboardingTitle.
  ///
  /// In en, this message translates to:
  /// **'Become a Seller'**
  String get sellerOnboardingTitle;

  /// No description provided for @sellerOnboardingSubtitle.
  ///
  /// In en, this message translates to:
  /// **'You do not have a seller shop yet. Complete seller onboarding to start selling.'**
  String get sellerOnboardingSubtitle;

  /// No description provided for @sellerStartOnboarding.
  ///
  /// In en, this message translates to:
  /// **'Start Seller Onboarding'**
  String get sellerStartOnboarding;

  /// No description provided for @sellerPendingTitle.
  ///
  /// In en, this message translates to:
  /// **'Verification Pending'**
  String get sellerPendingTitle;

  /// No description provided for @sellerPendingSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your seller application is under review by our team.'**
  String get sellerPendingSubtitle;

  /// No description provided for @sellerOnHoldTitle.
  ///
  /// In en, this message translates to:
  /// **'Seller Account On Hold'**
  String get sellerOnHoldTitle;

  /// No description provided for @sellerOnHoldSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your seller shop is currently on hold. Please contact support for details.'**
  String get sellerOnHoldSubtitle;

  /// No description provided for @sellerSuspendedTitle.
  ///
  /// In en, this message translates to:
  /// **'Seller Account Suspended'**
  String get sellerSuspendedTitle;

  /// No description provided for @sellerSuspendedSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your seller shop has been suspended and cannot accept orders.'**
  String get sellerSuspendedSubtitle;

  /// No description provided for @restrictedBannerTitle.
  ///
  /// In en, this message translates to:
  /// **'Account Restricted'**
  String get restrictedBannerTitle;

  /// No description provided for @restrictedBannerMessage.
  ///
  /// In en, this message translates to:
  /// **'Your account is currently restricted from placing or fulfilling orders.'**
  String get restrictedBannerMessage;

  /// No description provided for @restrictedUntilMessage.
  ///
  /// In en, this message translates to:
  /// **'Restriction active until: {date}'**
  String restrictedUntilMessage(String date);

  /// No description provided for @bannedTitle.
  ///
  /// In en, this message translates to:
  /// **'Account Banned'**
  String get bannedTitle;

  /// No description provided for @bannedMessage.
  ///
  /// In en, this message translates to:
  /// **'Your account has been permanently banned and cannot access Sabzi Wala.'**
  String get bannedMessage;

  /// No description provided for @anonymizedTitle.
  ///
  /// In en, this message translates to:
  /// **'Account Deleted'**
  String get anonymizedTitle;

  /// No description provided for @anonymizedMessage.
  ///
  /// In en, this message translates to:
  /// **'This account has been anonymized and is no longer active.'**
  String get anonymizedMessage;

  /// No description provided for @adminOnlyTitle.
  ///
  /// In en, this message translates to:
  /// **'Admin Web Dashboard Required'**
  String get adminOnlyTitle;

  /// No description provided for @adminOnlyMessage.
  ///
  /// In en, this message translates to:
  /// **'Administrator accounts cannot use the mobile app. Please sign in on the Sabzi Wala Admin Web Dashboard.'**
  String get adminOnlyMessage;

  /// No description provided for @loadingSession.
  ///
  /// In en, this message translates to:
  /// **'Loading your session...'**
  String get loadingSession;

  /// No description provided for @unexpectedError.
  ///
  /// In en, this message translates to:
  /// **'Something went wrong. Please try again.'**
  String get unexpectedError;
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['en', 'ur'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'en':
      return AppLocalizationsEn();
    case 'ur':
      return AppLocalizationsUr();
  }

  throw FlutterError(
    'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
    'an issue with the localizations generation tool. Please file an issue '
    'on GitHub with a reproducible sample app and the gen-l10n configuration '
    'that was used.',
  );
}
