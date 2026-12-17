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

  /// No description provided for @discoverTab.
  ///
  /// In en, this message translates to:
  /// **'Discover'**
  String get discoverTab;

  /// No description provided for @cartTab.
  ///
  /// In en, this message translates to:
  /// **'Cart'**
  String get cartTab;

  /// No description provided for @ordersTab.
  ///
  /// In en, this message translates to:
  /// **'Orders'**
  String get ordersTab;

  /// No description provided for @cityLabel.
  ///
  /// In en, this message translates to:
  /// **'City'**
  String get cityLabel;

  /// No description provided for @areaLabel.
  ///
  /// In en, this message translates to:
  /// **'Area'**
  String get areaLabel;

  /// No description provided for @allAreasLabel.
  ///
  /// In en, this message translates to:
  /// **'All Areas'**
  String get allAreasLabel;

  /// No description provided for @deliveryLabel.
  ///
  /// In en, this message translates to:
  /// **'Delivery'**
  String get deliveryLabel;

  /// No description provided for @pickupLabel.
  ///
  /// In en, this message translates to:
  /// **'Pickup'**
  String get pickupLabel;

  /// No description provided for @cityWideLabel.
  ///
  /// In en, this message translates to:
  /// **'City-wide'**
  String get cityWideLabel;

  /// No description provided for @searchHint.
  ///
  /// In en, this message translates to:
  /// **'Search shops, sabzi, aloo, pyaz...'**
  String get searchHint;

  /// No description provided for @manualLocationButton.
  ///
  /// In en, this message translates to:
  /// **'Set Lat/Lng'**
  String get manualLocationButton;

  /// No description provided for @latitudeLabel.
  ///
  /// In en, this message translates to:
  /// **'Latitude'**
  String get latitudeLabel;

  /// No description provided for @longitudeLabel.
  ///
  /// In en, this message translates to:
  /// **'Longitude'**
  String get longitudeLabel;

  /// No description provided for @snapLocationButton.
  ///
  /// In en, this message translates to:
  /// **'Snap Location'**
  String get snapLocationButton;

  /// No description provided for @snappedToArea.
  ///
  /// In en, this message translates to:
  /// **'Snapped to {area}'**
  String snappedToArea(String area);

  /// No description provided for @outsideThreshold.
  ///
  /// In en, this message translates to:
  /// **'Outside delivery zone threshold'**
  String get outsideThreshold;

  /// No description provided for @openBadge.
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get openBadge;

  /// No description provided for @closedBadge.
  ///
  /// In en, this message translates to:
  /// **'Closed'**
  String get closedBadge;

  /// No description provided for @kmAway.
  ///
  /// In en, this message translates to:
  /// **'{km} km'**
  String kmAway(String km);

  /// No description provided for @deliveryFeeLabel.
  ///
  /// In en, this message translates to:
  /// **'Delivery: {fee}'**
  String deliveryFeeLabel(String fee);

  /// No description provided for @freeLabel.
  ///
  /// In en, this message translates to:
  /// **'Free'**
  String get freeLabel;

  /// No description provided for @minOrderLabel.
  ///
  /// In en, this message translates to:
  /// **'Min order: {amount}'**
  String minOrderLabel(String amount);

  /// No description provided for @noShopsFound.
  ///
  /// In en, this message translates to:
  /// **'No shops found for your location and filter.'**
  String get noShopsFound;

  /// No description provided for @shopsSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Shops'**
  String get shopsSectionTitle;

  /// No description provided for @productsSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Products'**
  String get productsSectionTitle;

  /// No description provided for @comparePricesButton.
  ///
  /// In en, this message translates to:
  /// **'Compare Prices'**
  String get comparePricesButton;

  /// No description provided for @listingsTab.
  ///
  /// In en, this message translates to:
  /// **'Items'**
  String get listingsTab;

  /// No description provided for @reviewsTab.
  ///
  /// In en, this message translates to:
  /// **'Reviews'**
  String get reviewsTab;

  /// No description provided for @addToCartButton.
  ///
  /// In en, this message translates to:
  /// **'Add'**
  String get addToCartButton;

  /// No description provided for @addedToCart.
  ///
  /// In en, this message translates to:
  /// **'Added to cart'**
  String get addedToCart;

  /// No description provided for @outOfStockBadge.
  ///
  /// In en, this message translates to:
  /// **'Unavailable'**
  String get outOfStockBadge;

  /// No description provided for @limitedStockLabel.
  ///
  /// In en, this message translates to:
  /// **'Stock: {qty}'**
  String limitedStockLabel(String qty);

  /// No description provided for @noListingsFound.
  ///
  /// In en, this message translates to:
  /// **'No items available in this shop.'**
  String get noListingsFound;

  /// No description provided for @noReviewsFound.
  ///
  /// In en, this message translates to:
  /// **'No reviews yet.'**
  String get noReviewsFound;

  /// No description provided for @priceCompareTitle.
  ///
  /// In en, this message translates to:
  /// **'Price Comparison'**
  String get priceCompareTitle;

  /// No description provided for @perUnitLabel.
  ///
  /// In en, this message translates to:
  /// **'{price} / {unit}'**
  String perUnitLabel(String price, String unit);

  /// No description provided for @cartTitle.
  ///
  /// In en, this message translates to:
  /// **'Your Cart'**
  String get cartTitle;

  /// No description provided for @emptyCartTitle.
  ///
  /// In en, this message translates to:
  /// **'Your cart is empty'**
  String get emptyCartTitle;

  /// No description provided for @emptyCartSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Add fresh vegetables from nearby shops to get started.'**
  String get emptyCartSubtitle;

  /// No description provided for @clearCartButton.
  ///
  /// In en, this message translates to:
  /// **'Clear Cart'**
  String get clearCartButton;

  /// No description provided for @sellerSwitchTitle.
  ///
  /// In en, this message translates to:
  /// **'Switch Seller?'**
  String get sellerSwitchTitle;

  /// No description provided for @sellerSwitchMessage.
  ///
  /// In en, this message translates to:
  /// **'Your cart already has items from another shop. Replace cart with this item?'**
  String get sellerSwitchMessage;

  /// No description provided for @switchSellerConfirm.
  ///
  /// In en, this message translates to:
  /// **'Replace Cart'**
  String get switchSellerConfirm;

  /// No description provided for @cancelButton.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get cancelButton;

  /// No description provided for @guestCheckoutPrompt.
  ///
  /// In en, this message translates to:
  /// **'Sign in to save your cart and place a Cash on Delivery order.'**
  String get guestCheckoutPrompt;

  /// No description provided for @signInToCheckout.
  ///
  /// In en, this message translates to:
  /// **'Sign In to Checkout'**
  String get signInToCheckout;

  /// No description provided for @proceedToCheckout.
  ///
  /// In en, this message translates to:
  /// **'Proceed to Checkout'**
  String get proceedToCheckout;

  /// No description provided for @subtotalLabel.
  ///
  /// In en, this message translates to:
  /// **'Items Subtotal'**
  String get subtotalLabel;

  /// No description provided for @platformFeeLabel.
  ///
  /// In en, this message translates to:
  /// **'Platform Fee'**
  String get platformFeeLabel;

  /// No description provided for @estimatedTotalLabel.
  ///
  /// In en, this message translates to:
  /// **'Estimated Total'**
  String get estimatedTotalLabel;

  /// No description provided for @minOrderNotMet.
  ///
  /// In en, this message translates to:
  /// **'Minimum order amount not met.'**
  String get minOrderNotMet;

  /// No description provided for @unavailableItemsInCart.
  ///
  /// In en, this message translates to:
  /// **'Some items in your cart are currently unavailable.'**
  String get unavailableItemsInCart;

  /// No description provided for @cartMergeWarningsTitle.
  ///
  /// In en, this message translates to:
  /// **'Cart updated after sign-in'**
  String get cartMergeWarningsTitle;

  /// No description provided for @checkoutTitle.
  ///
  /// In en, this message translates to:
  /// **'Checkout (COD)'**
  String get checkoutTitle;

  /// No description provided for @deliveryAddressTitle.
  ///
  /// In en, this message translates to:
  /// **'Delivery Address'**
  String get deliveryAddressTitle;

  /// No description provided for @addAddressButton.
  ///
  /// In en, this message translates to:
  /// **'Add Address'**
  String get addAddressButton;

  /// No description provided for @addressLabelField.
  ///
  /// In en, this message translates to:
  /// **'Label (e.g. Home)'**
  String get addressLabelField;

  /// No description provided for @streetAddressField.
  ///
  /// In en, this message translates to:
  /// **'Street Address'**
  String get streetAddressField;

  /// No description provided for @landmarkField.
  ///
  /// In en, this message translates to:
  /// **'Landmark (optional)'**
  String get landmarkField;

  /// No description provided for @saveAddressButton.
  ///
  /// In en, this message translates to:
  /// **'Save Address'**
  String get saveAddressButton;

  /// No description provided for @contactPhoneLabel.
  ///
  /// In en, this message translates to:
  /// **'Contact Phone (Pakistan)'**
  String get contactPhoneLabel;

  /// No description provided for @phoneHint.
  ///
  /// In en, this message translates to:
  /// **'03001234567 or +923001234567'**
  String get phoneHint;

  /// No description provided for @invalidPhoneError.
  ///
  /// In en, this message translates to:
  /// **'Enter a valid Pakistani mobile number (03XXXXXXXXX or +923XXXXXXXXX).'**
  String get invalidPhoneError;

  /// No description provided for @unavailablePrefTitle.
  ///
  /// In en, this message translates to:
  /// **'If an item is unavailable'**
  String get unavailablePrefTitle;

  /// No description provided for @prefAskMeFirst.
  ///
  /// In en, this message translates to:
  /// **'Ask me first'**
  String get prefAskMeFirst;

  /// No description provided for @prefRemoveRest.
  ///
  /// In en, this message translates to:
  /// **'Remove & deliver rest'**
  String get prefRemoveRest;

  /// No description provided for @prefCancelOrder.
  ///
  /// In en, this message translates to:
  /// **'Cancel entire order'**
  String get prefCancelOrder;

  /// No description provided for @codSummaryTitle.
  ///
  /// In en, this message translates to:
  /// **'Cash on Delivery Summary'**
  String get codSummaryTitle;

  /// No description provided for @placeOrderButton.
  ///
  /// In en, this message translates to:
  /// **'Place COD Order'**
  String get placeOrderButton;

  /// No description provided for @orderPlacedSuccess.
  ///
  /// In en, this message translates to:
  /// **'Order placed successfully!'**
  String get orderPlacedSuccess;

  /// No description provided for @selectAddressError.
  ///
  /// In en, this message translates to:
  /// **'Please select or add a delivery address.'**
  String get selectAddressError;

  /// No description provided for @activeOrdersTab.
  ///
  /// In en, this message translates to:
  /// **'Active'**
  String get activeOrdersTab;

  /// No description provided for @orderHistoryTab.
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get orderHistoryTab;

  /// No description provided for @noOrdersFound.
  ///
  /// In en, this message translates to:
  /// **'No orders found.'**
  String get noOrdersFound;

  /// No description provided for @orderStatusLabel.
  ///
  /// In en, this message translates to:
  /// **'Order'**
  String get orderStatusLabel;

  /// No description provided for @paymentStatusLabel.
  ///
  /// In en, this message translates to:
  /// **'Payment'**
  String get paymentStatusLabel;

  /// No description provided for @deliveryStatusLabel.
  ///
  /// In en, this message translates to:
  /// **'Delivery'**
  String get deliveryStatusLabel;

  /// No description provided for @orderItemsTitle.
  ///
  /// In en, this message translates to:
  /// **'Order Items'**
  String get orderItemsTitle;

  /// No description provided for @statusTimelineTitle.
  ///
  /// In en, this message translates to:
  /// **'Status Timeline'**
  String get statusTimelineTitle;

  /// No description provided for @maskedPhoneNotice.
  ///
  /// In en, this message translates to:
  /// **'Contact number masked until active fulfilment'**
  String get maskedPhoneNotice;

  /// No description provided for @cancelOrderButton.
  ///
  /// In en, this message translates to:
  /// **'Cancel Order'**
  String get cancelOrderButton;

  /// No description provided for @confirmCancelTitle.
  ///
  /// In en, this message translates to:
  /// **'Cancel Order?'**
  String get confirmCancelTitle;

  /// No description provided for @cancelNoteHint.
  ///
  /// In en, this message translates to:
  /// **'Optional reason'**
  String get cancelNoteHint;

  /// No description provided for @confirmReceivedButton.
  ///
  /// In en, this message translates to:
  /// **'Confirm Received'**
  String get confirmReceivedButton;

  /// No description provided for @proposalPendingTitle.
  ///
  /// In en, this message translates to:
  /// **'Seller Change Proposal (OP-05)'**
  String get proposalPendingTitle;

  /// No description provided for @approveProposalButton.
  ///
  /// In en, this message translates to:
  /// **'Approve'**
  String get approveProposalButton;

  /// No description provided for @rejectProposalButton.
  ///
  /// In en, this message translates to:
  /// **'Reject'**
  String get rejectProposalButton;

  /// No description provided for @pickupCodeLabel.
  ///
  /// In en, this message translates to:
  /// **'Pickup Code'**
  String get pickupCodeLabel;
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
