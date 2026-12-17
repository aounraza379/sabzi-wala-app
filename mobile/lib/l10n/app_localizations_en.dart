// ignore: unused_import
import 'package:intl/intl.dart' as intl;

import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get appTitle => 'Sabzi Wala';

  @override
  String get signIn => 'Sign In';

  @override
  String get signUp => 'Sign Up';

  @override
  String get resetPassword => 'Reset Password';

  @override
  String get signOut => 'Sign Out';

  @override
  String get continueAsGuest => 'Continue as Guest';

  @override
  String get emailLabel => 'Email';

  @override
  String get passwordLabel => 'Password';

  @override
  String get fullNameLabel => 'Full Name';

  @override
  String get forgotPassword => 'Forgot Password?';

  @override
  String get sendResetLink => 'Send Reset Link';

  @override
  String get resetLinkSent => 'Password reset link sent to your email.';

  @override
  String get signUpSuccess =>
      'Account created! Please check your email to confirm, then sign in.';

  @override
  String get needAccount => 'Don\'t have an account? Sign Up';

  @override
  String get haveAccount => 'Already have an account? Sign In';

  @override
  String get backToSignIn => 'Back to Sign In';

  @override
  String get emailRequired => 'Please enter a valid email address.';

  @override
  String get passwordTooShort => 'Password must be at least 6 characters.';

  @override
  String get fullNameRequired => 'Please enter your full name.';

  @override
  String get guestMode => 'Guest Mode';

  @override
  String get customerMode => 'Customer Mode';

  @override
  String get sellerMode => 'Seller Mode';

  @override
  String get switchMode => 'Switch Mode';

  @override
  String get languageLabel => 'Language';

  @override
  String get englishLabel => 'English';

  @override
  String get urduLabel => 'اردو';

  @override
  String get guestTitle => 'Browse Sabzi Wala';

  @override
  String get guestSubtitle =>
      'You are browsing as a guest. Sign in to place orders or manage a shop.';

  @override
  String get customerHomeTitle => 'Customer Home';

  @override
  String get customerHomeSubtitle =>
      'Fresh vegetables from nearby Faisalabad sellers — coming in the next milestone.';

  @override
  String get sellerHomeTitle => 'Seller Dashboard';

  @override
  String get sellerHomeSubtitle =>
      'Your verified shop is active. Catalogue and order tools are coming soon.';

  @override
  String get sellerOnboardingTitle => 'Become a Seller';

  @override
  String get sellerOnboardingSubtitle =>
      'You do not have a seller shop yet. Complete seller onboarding to start selling.';

  @override
  String get sellerStartOnboarding => 'Start Seller Onboarding';

  @override
  String get sellerPendingTitle => 'Verification Pending';

  @override
  String get sellerPendingSubtitle =>
      'Your seller application is under review by our team.';

  @override
  String get sellerOnHoldTitle => 'Seller Account On Hold';

  @override
  String get sellerOnHoldSubtitle =>
      'Your seller shop is currently on hold. Please contact support for details.';

  @override
  String get sellerSuspendedTitle => 'Seller Account Suspended';

  @override
  String get sellerSuspendedSubtitle =>
      'Your seller shop has been suspended and cannot accept orders.';

  @override
  String get restrictedBannerTitle => 'Account Restricted';

  @override
  String get restrictedBannerMessage =>
      'Your account is currently restricted from placing or fulfilling orders.';

  @override
  String restrictedUntilMessage(String date) {
    return 'Restriction active until: $date';
  }

  @override
  String get bannedTitle => 'Account Banned';

  @override
  String get bannedMessage =>
      'Your account has been permanently banned and cannot access Sabzi Wala.';

  @override
  String get anonymizedTitle => 'Account Deleted';

  @override
  String get anonymizedMessage =>
      'This account has been anonymized and is no longer active.';

  @override
  String get adminOnlyTitle => 'Admin Web Dashboard Required';

  @override
  String get adminOnlyMessage =>
      'Administrator accounts cannot use the mobile app. Please sign in on the Sabzi Wala Admin Web Dashboard.';

  @override
  String get loadingSession => 'Loading your session...';

  @override
  String get unexpectedError => 'Something went wrong. Please try again.';
}
