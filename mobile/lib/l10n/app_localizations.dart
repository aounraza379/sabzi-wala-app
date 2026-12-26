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

  /// No description provided for @appTagline.
  ///
  /// In en, this message translates to:
  /// **'Fresh Vegetables from Local Shops'**
  String get appTagline;

  /// No description provided for @showPasswordTooltip.
  ///
  /// In en, this message translates to:
  /// **'Show password'**
  String get showPasswordTooltip;

  /// No description provided for @hidePasswordTooltip.
  ///
  /// In en, this message translates to:
  /// **'Hide password'**
  String get hidePasswordTooltip;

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
  /// **'Fresh vegetables from verified Faisalabad sellers, delivered to your door.'**
  String get customerHomeSubtitle;

  /// No description provided for @sellerHomeTitle.
  ///
  /// In en, this message translates to:
  /// **'Seller Dashboard'**
  String get sellerHomeTitle;

  /// No description provided for @sellerHomeSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your verified shop is active. Manage listings, availability, and orders.'**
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

  /// No description provided for @temporarilyClosedBadge.
  ///
  /// In en, this message translates to:
  /// **'Temporarily Closed'**
  String get temporarilyClosedBadge;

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
  /// **'Nearby Famous Place (Optional)'**
  String get landmarkField;

  /// No description provided for @landmarkHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. Near D-Ground Park or Jamia Masjid'**
  String get landmarkHint;

  /// No description provided for @saveAddressButton.
  ///
  /// In en, this message translates to:
  /// **'Save Address'**
  String get saveAddressButton;

  /// No description provided for @editAddressButton.
  ///
  /// In en, this message translates to:
  /// **'Edit Address'**
  String get editAddressButton;

  /// No description provided for @deleteAddressButton.
  ///
  /// In en, this message translates to:
  /// **'Delete Address'**
  String get deleteAddressButton;

  /// No description provided for @deleteAddressConfirmTitle.
  ///
  /// In en, this message translates to:
  /// **'Delete this address?'**
  String get deleteAddressConfirmTitle;

  /// No description provided for @deleteAddressConfirmBody.
  ///
  /// In en, this message translates to:
  /// **'This saved address will be removed from your account.'**
  String get deleteAddressConfirmBody;

  /// No description provided for @addressSavedSuccess.
  ///
  /// In en, this message translates to:
  /// **'Address saved.'**
  String get addressSavedSuccess;

  /// No description provided for @addressDeletedSuccess.
  ///
  /// In en, this message translates to:
  /// **'Address deleted.'**
  String get addressDeletedSuccess;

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
  /// **'Enter a valid Pakistan mobile number (e.g. 03001234567)'**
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

  /// No description provided for @sellerTabOrders.
  ///
  /// In en, this message translates to:
  /// **'Orders'**
  String get sellerTabOrders;

  /// No description provided for @sellerTabCatalogue.
  ///
  /// In en, this message translates to:
  /// **'Catalogue'**
  String get sellerTabCatalogue;

  /// No description provided for @sellerTabSetup.
  ///
  /// In en, this message translates to:
  /// **'Shop Setup'**
  String get sellerTabSetup;

  /// No description provided for @sellerAdditionalDocsTitle.
  ///
  /// In en, this message translates to:
  /// **'Verification Pending'**
  String get sellerAdditionalDocsTitle;

  /// No description provided for @sellerAdditionalDocsSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your shop application is under review. You can upload additional verification documents if needed.'**
  String get sellerAdditionalDocsSubtitle;

  /// No description provided for @sellerSubmitAdditionalDocs.
  ///
  /// In en, this message translates to:
  /// **'Submit Additional Documents'**
  String get sellerSubmitAdditionalDocs;

  /// No description provided for @sellerCityLabel.
  ///
  /// In en, this message translates to:
  /// **'City'**
  String get sellerCityLabel;

  /// No description provided for @sellerAreaLabel.
  ///
  /// In en, this message translates to:
  /// **'Area'**
  String get sellerAreaLabel;

  /// No description provided for @sellerShopNameEnLabel.
  ///
  /// In en, this message translates to:
  /// **'Shop Name (English)'**
  String get sellerShopNameEnLabel;

  /// No description provided for @sellerShopNameUrLabel.
  ///
  /// In en, this message translates to:
  /// **'Shop Name (Urdu)'**
  String get sellerShopNameUrLabel;

  /// No description provided for @sellerOwnerNameLabel.
  ///
  /// In en, this message translates to:
  /// **'Owner Full Name'**
  String get sellerOwnerNameLabel;

  /// No description provided for @sellerContactPhoneLabel.
  ///
  /// In en, this message translates to:
  /// **'Contact Phone'**
  String get sellerContactPhoneLabel;

  /// No description provided for @sellerShopAddressLabel.
  ///
  /// In en, this message translates to:
  /// **'Shop Address'**
  String get sellerShopAddressLabel;

  /// No description provided for @sellerLatLabel.
  ///
  /// In en, this message translates to:
  /// **'Latitude'**
  String get sellerLatLabel;

  /// No description provided for @sellerLngLabel.
  ///
  /// In en, this message translates to:
  /// **'Longitude'**
  String get sellerLngLabel;

  /// No description provided for @sellerPickupEnabled.
  ///
  /// In en, this message translates to:
  /// **'Pickup Enabled'**
  String get sellerPickupEnabled;

  /// No description provided for @sellerDeliveryEnabled.
  ///
  /// In en, this message translates to:
  /// **'Delivery Enabled'**
  String get sellerDeliveryEnabled;

  /// No description provided for @sellerMaxRadiusLabel.
  ///
  /// In en, this message translates to:
  /// **'Max Delivery Radius (km)'**
  String get sellerMaxRadiusLabel;

  /// No description provided for @sellerDefaultDeliveryFeeLabel.
  ///
  /// In en, this message translates to:
  /// **'Default Delivery Fee (PKR)'**
  String get sellerDefaultDeliveryFeeLabel;

  /// No description provided for @sellerMinOrderAmountLabel.
  ///
  /// In en, this message translates to:
  /// **'Min Order Amount (PKR)'**
  String get sellerMinOrderAmountLabel;

  /// No description provided for @sellerRequestReasonLabel.
  ///
  /// In en, this message translates to:
  /// **'Notes / Request Reason (optional)'**
  String get sellerRequestReasonLabel;

  /// No description provided for @sellerUploadDocument.
  ///
  /// In en, this message translates to:
  /// **'Add Document'**
  String get sellerUploadDocument;

  /// No description provided for @sellerDocTypeLabel.
  ///
  /// In en, this message translates to:
  /// **'Document Type'**
  String get sellerDocTypeLabel;

  /// No description provided for @sellerUploadedDocsCount.
  ///
  /// In en, this message translates to:
  /// **'{count} document(s) uploaded'**
  String sellerUploadedDocsCount(int count);

  /// No description provided for @sellerSubmitOnboarding.
  ///
  /// In en, this message translates to:
  /// **'Submit Shop Application'**
  String get sellerSubmitOnboarding;

  /// No description provided for @sellerOnboardingSubmitted.
  ///
  /// In en, this message translates to:
  /// **'Application submitted! Verification is pending.'**
  String get sellerOnboardingSubmitted;

  /// No description provided for @sellerAdditionalDocsSubmitted.
  ///
  /// In en, this message translates to:
  /// **'Additional documents submitted.'**
  String get sellerAdditionalDocsSubmitted;

  /// No description provided for @sellerNeedAtLeastOneDoc.
  ///
  /// In en, this message translates to:
  /// **'Please upload at least one verification document.'**
  String get sellerNeedAtLeastOneDoc;

  /// No description provided for @sellerSaveProfile.
  ///
  /// In en, this message translates to:
  /// **'Save Shop Profile'**
  String get sellerSaveProfile;

  /// No description provided for @sellerProfileSaved.
  ///
  /// In en, this message translates to:
  /// **'Shop profile saved.'**
  String get sellerProfileSaved;

  /// No description provided for @sellerAvailabilityTitle.
  ///
  /// In en, this message translates to:
  /// **'Shop Availability'**
  String get sellerAvailabilityTitle;

  /// No description provided for @sellerManuallyOpen.
  ///
  /// In en, this message translates to:
  /// **'Shop Manually Open'**
  String get sellerManuallyOpen;

  /// No description provided for @sellerTempClosedUntilLabel.
  ///
  /// In en, this message translates to:
  /// **'Temp Closed Reason'**
  String get sellerTempClosedUntilLabel;

  /// No description provided for @sellerCloseFor2Hours.
  ///
  /// In en, this message translates to:
  /// **'Temp Close (2h)'**
  String get sellerCloseFor2Hours;

  /// No description provided for @sellerClearTempClose.
  ///
  /// In en, this message translates to:
  /// **'Reopen Now'**
  String get sellerClearTempClose;

  /// No description provided for @sellerVacationStartLabel.
  ///
  /// In en, this message translates to:
  /// **'Vacation Start (YYYY-MM-DD)'**
  String get sellerVacationStartLabel;

  /// No description provided for @sellerVacationEndLabel.
  ///
  /// In en, this message translates to:
  /// **'Vacation End (YYYY-MM-DD)'**
  String get sellerVacationEndLabel;

  /// No description provided for @sellerSaveAvailability.
  ///
  /// In en, this message translates to:
  /// **'Save Availability'**
  String get sellerSaveAvailability;

  /// No description provided for @sellerOpeningHoursTitle.
  ///
  /// In en, this message translates to:
  /// **'Opening Hours'**
  String get sellerOpeningHoursTitle;

  /// No description provided for @sellerSaveOpeningHours.
  ///
  /// In en, this message translates to:
  /// **'Save Opening Hours'**
  String get sellerSaveOpeningHours;

  /// No description provided for @sellerAddSlot.
  ///
  /// In en, this message translates to:
  /// **'Add Slot'**
  String get sellerAddSlot;

  /// No description provided for @sellerServiceAreasTitle.
  ///
  /// In en, this message translates to:
  /// **'Service Areas'**
  String get sellerServiceAreasTitle;

  /// No description provided for @sellerSaveServiceAreas.
  ///
  /// In en, this message translates to:
  /// **'Save Service Areas'**
  String get sellerSaveServiceAreas;

  /// No description provided for @sellerFeeOverrideLabel.
  ///
  /// In en, this message translates to:
  /// **'Fee Override (PKR)'**
  String get sellerFeeOverrideLabel;

  /// No description provided for @sellerCategoriesTitle.
  ///
  /// In en, this message translates to:
  /// **'Shop Categories'**
  String get sellerCategoriesTitle;

  /// No description provided for @sellerAddCategory.
  ///
  /// In en, this message translates to:
  /// **'Add Category'**
  String get sellerAddCategory;

  /// No description provided for @sellerCategoryNameEn.
  ///
  /// In en, this message translates to:
  /// **'Category Name (EN)'**
  String get sellerCategoryNameEn;

  /// No description provided for @sellerCategoryNameUr.
  ///
  /// In en, this message translates to:
  /// **'Category Name (UR)'**
  String get sellerCategoryNameUr;

  /// No description provided for @sellerGlobalProductsTitle.
  ///
  /// In en, this message translates to:
  /// **'Global Product Catalogue'**
  String get sellerGlobalProductsTitle;

  /// No description provided for @sellerSearchGlobalProducts.
  ///
  /// In en, this message translates to:
  /// **'Search global products...'**
  String get sellerSearchGlobalProducts;

  /// No description provided for @sellerImportProduct.
  ///
  /// In en, this message translates to:
  /// **'Import'**
  String get sellerImportProduct;

  /// No description provided for @sellerSuggestGlobalProduct.
  ///
  /// In en, this message translates to:
  /// **'Suggest New Product'**
  String get sellerSuggestGlobalProduct;

  /// No description provided for @sellerListingsTitle.
  ///
  /// In en, this message translates to:
  /// **'My Listings'**
  String get sellerListingsTitle;

  /// No description provided for @sellerAddListing.
  ///
  /// In en, this message translates to:
  /// **'Add Listing'**
  String get sellerAddListing;

  /// No description provided for @sellerTitleEnLabel.
  ///
  /// In en, this message translates to:
  /// **'Item Name'**
  String get sellerTitleEnLabel;

  /// No description provided for @sellerTitleUrLabel.
  ///
  /// In en, this message translates to:
  /// **'Urdu Name (Optional)'**
  String get sellerTitleUrLabel;

  /// No description provided for @sellerPricePkrLabel.
  ///
  /// In en, this message translates to:
  /// **'Price (PKR)'**
  String get sellerPricePkrLabel;

  /// No description provided for @sellerUnitTypeLabel.
  ///
  /// In en, this message translates to:
  /// **'Unit Type'**
  String get sellerUnitTypeLabel;

  /// No description provided for @sellerCustomUnitLabel.
  ///
  /// In en, this message translates to:
  /// **'Custom Unit Label'**
  String get sellerCustomUnitLabel;

  /// No description provided for @sellerStockModeLabel.
  ///
  /// In en, this message translates to:
  /// **'Stock Mode'**
  String get sellerStockModeLabel;

  /// No description provided for @stockModeCountLabel.
  ///
  /// In en, this message translates to:
  /// **'Count Stock (e.g. 50 kg)'**
  String get stockModeCountLabel;

  /// No description provided for @stockModeToggleLabel.
  ///
  /// In en, this message translates to:
  /// **'Just Available / Out of Stock'**
  String get stockModeToggleLabel;

  /// No description provided for @stockLeftLabel.
  ///
  /// In en, this message translates to:
  /// **'{qty} {unit} left'**
  String stockLeftLabel(String qty, String unit);

  /// No description provided for @inStockBadge.
  ///
  /// In en, this message translates to:
  /// **'In Stock'**
  String get inStockBadge;

  /// No description provided for @outOfStockStatusBadge.
  ///
  /// In en, this message translates to:
  /// **'Out of Stock'**
  String get outOfStockStatusBadge;

  /// No description provided for @sellerStockQtyLabel.
  ///
  /// In en, this message translates to:
  /// **'Stock Quantity'**
  String get sellerStockQtyLabel;

  /// No description provided for @sellerAvailableToggle.
  ///
  /// In en, this message translates to:
  /// **'Available for Sale'**
  String get sellerAvailableToggle;

  /// No description provided for @sellerAcknowledgeUpdate.
  ///
  /// In en, this message translates to:
  /// **'Update from Global'**
  String get sellerAcknowledgeUpdate;

  /// No description provided for @sellerUnresolvedReservationsTitle.
  ///
  /// In en, this message translates to:
  /// **'Cannot Change Stock Mode'**
  String get sellerUnresolvedReservationsTitle;

  /// No description provided for @sellerUnresolvedReservationsBody.
  ///
  /// In en, this message translates to:
  /// **'This listing has active order reservations. Complete or resolve pending orders before switching between NUMERICAL and TOGGLE stock mode.'**
  String get sellerUnresolvedReservationsBody;

  /// No description provided for @sellerOrderTabNew.
  ///
  /// In en, this message translates to:
  /// **'New'**
  String get sellerOrderTabNew;

  /// No description provided for @sellerOrderTabPreparing.
  ///
  /// In en, this message translates to:
  /// **'Preparing'**
  String get sellerOrderTabPreparing;

  /// No description provided for @sellerOrderTabDispatchReady.
  ///
  /// In en, this message translates to:
  /// **'Ready / Out'**
  String get sellerOrderTabDispatchReady;

  /// No description provided for @sellerOrderTabCompleted.
  ///
  /// In en, this message translates to:
  /// **'Completed'**
  String get sellerOrderTabCompleted;

  /// No description provided for @sellerOrderTabCancelled.
  ///
  /// In en, this message translates to:
  /// **'Cancelled'**
  String get sellerOrderTabCancelled;

  /// No description provided for @sellerNoOrdersInTab.
  ///
  /// In en, this message translates to:
  /// **'No orders in this tab.'**
  String get sellerNoOrdersInTab;

  /// No description provided for @sellerAcceptOrder.
  ///
  /// In en, this message translates to:
  /// **'Accept Order'**
  String get sellerAcceptOrder;

  /// No description provided for @sellerRejectOrder.
  ///
  /// In en, this message translates to:
  /// **'Reject Order'**
  String get sellerRejectOrder;

  /// No description provided for @sellerEtaMinutesLabel.
  ///
  /// In en, this message translates to:
  /// **'ETA (minutes, optional)'**
  String get sellerEtaMinutesLabel;

  /// No description provided for @sellerRejectReasonLabel.
  ///
  /// In en, this message translates to:
  /// **'Rejection Reason'**
  String get sellerRejectReasonLabel;

  /// No description provided for @sellerStartPreparing.
  ///
  /// In en, this message translates to:
  /// **'Start Preparing'**
  String get sellerStartPreparing;

  /// No description provided for @sellerReadyForPickup.
  ///
  /// In en, this message translates to:
  /// **'Ready for Pickup'**
  String get sellerReadyForPickup;

  /// No description provided for @sellerDispatchOrder.
  ///
  /// In en, this message translates to:
  /// **'Dispatch Order'**
  String get sellerDispatchOrder;

  /// No description provided for @sellerRevisedEtaLabel.
  ///
  /// In en, this message translates to:
  /// **'Revised ETA (minutes, optional)'**
  String get sellerRevisedEtaLabel;

  /// No description provided for @sellerPrepCancelRespondTitle.
  ///
  /// In en, this message translates to:
  /// **'Customer Cancellation Request'**
  String get sellerPrepCancelRespondTitle;

  /// No description provided for @sellerAcceptCancel.
  ///
  /// In en, this message translates to:
  /// **'Accept Cancel'**
  String get sellerAcceptCancel;

  /// No description provided for @sellerRejectCancel.
  ///
  /// In en, this message translates to:
  /// **'Reject Cancel'**
  String get sellerRejectCancel;

  /// No description provided for @sellerEmergencyCancel.
  ///
  /// In en, this message translates to:
  /// **'Emergency Cancel'**
  String get sellerEmergencyCancel;

  /// No description provided for @sellerUnavailableItems.
  ///
  /// In en, this message translates to:
  /// **'Mark Unavailable Items'**
  String get sellerUnavailableItems;

  /// No description provided for @sellerHandoverSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Handover & COD Check'**
  String get sellerHandoverSectionTitle;

  /// No description provided for @sellerCashReceivedLabel.
  ///
  /// In en, this message translates to:
  /// **'Cash Received'**
  String get sellerCashReceivedLabel;

  /// No description provided for @sellerCollectedCashLabel.
  ///
  /// In en, this message translates to:
  /// **'Collected Cash (PKR)'**
  String get sellerCollectedCashLabel;

  /// No description provided for @sellerDiscrepancyNoteLabel.
  ///
  /// In en, this message translates to:
  /// **'Discrepancy Note (if short/over)'**
  String get sellerDiscrepancyNoteLabel;

  /// No description provided for @sellerConfirmHandover.
  ///
  /// In en, this message translates to:
  /// **'Complete Handover'**
  String get sellerConfirmHandover;

  /// No description provided for @sellerFailedHandover.
  ///
  /// In en, this message translates to:
  /// **'Report Failed Handover'**
  String get sellerFailedHandover;

  /// No description provided for @sellerFailedReasonLabel.
  ///
  /// In en, this message translates to:
  /// **'Failure Reason'**
  String get sellerFailedReasonLabel;

  /// No description provided for @sellerRestoreStockToggle.
  ///
  /// In en, this message translates to:
  /// **'Restore Stock'**
  String get sellerRestoreStockToggle;

  /// No description provided for @sellerNoteLabel.
  ///
  /// In en, this message translates to:
  /// **'Note'**
  String get sellerNoteLabel;

  /// No description provided for @commonCancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get commonCancel;

  /// No description provided for @commonSave.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get commonSave;

  /// No description provided for @commonClose.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get commonClose;

  /// No description provided for @commonFieldRequired.
  ///
  /// In en, this message translates to:
  /// **'Required'**
  String get commonFieldRequired;

  /// No description provided for @disputesSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Disputes & Issues'**
  String get disputesSectionTitle;

  /// No description provided for @issueWindowActiveNotice.
  ///
  /// In en, this message translates to:
  /// **'2-hour issue window is active'**
  String get issueWindowActiveNotice;

  /// No description provided for @issueWindowExpiredNotice.
  ///
  /// In en, this message translates to:
  /// **'Issue window has ended'**
  String get issueWindowExpiredNotice;

  /// No description provided for @fileComplaintButton.
  ///
  /// In en, this message translates to:
  /// **'File Complaint'**
  String get fileComplaintButton;

  /// No description provided for @complaintTypeLabel.
  ///
  /// In en, this message translates to:
  /// **'Complaint Type'**
  String get complaintTypeLabel;

  /// No description provided for @complaintDescriptionLabel.
  ///
  /// In en, this message translates to:
  /// **'Describe the issue'**
  String get complaintDescriptionLabel;

  /// No description provided for @submitComplaintButton.
  ///
  /// In en, this message translates to:
  /// **'Submit Complaint'**
  String get submitComplaintButton;

  /// No description provided for @complaintFiledTitle.
  ///
  /// In en, this message translates to:
  /// **'Complaint Filed'**
  String get complaintFiledTitle;

  /// No description provided for @complaintOpenNotice.
  ///
  /// In en, this message translates to:
  /// **'An open complaint is active on this order.'**
  String get complaintOpenNotice;

  /// No description provided for @reportCodDiscrepancyButton.
  ///
  /// In en, this message translates to:
  /// **'Report COD Discrepancy'**
  String get reportCodDiscrepancyButton;

  /// No description provided for @claimedCashLabel.
  ///
  /// In en, this message translates to:
  /// **'Actual Cash Paid (PKR)'**
  String get claimedCashLabel;

  /// No description provided for @codDiscrepancyDescriptionLabel.
  ///
  /// In en, this message translates to:
  /// **'Explain the cash difference'**
  String get codDiscrepancyDescriptionLabel;

  /// No description provided for @submitCodDiscrepancyButton.
  ///
  /// In en, this message translates to:
  /// **'Submit Discrepancy'**
  String get submitCodDiscrepancyButton;

  /// No description provided for @codDiscrepancyTitle.
  ///
  /// In en, this message translates to:
  /// **'COD Discrepancy'**
  String get codDiscrepancyTitle;

  /// No description provided for @addCustomerNoteButton.
  ///
  /// In en, this message translates to:
  /// **'Add Customer Note'**
  String get addCustomerNoteButton;

  /// No description provided for @customerNoteLabel.
  ///
  /// In en, this message translates to:
  /// **'Your Note'**
  String get customerNoteLabel;

  /// No description provided for @submitCustomerNoteButton.
  ///
  /// In en, this message translates to:
  /// **'Submit Note'**
  String get submitCustomerNoteButton;

  /// No description provided for @evidenceAttachButton.
  ///
  /// In en, this message translates to:
  /// **'Attach Evidence (<= 5 MB)'**
  String get evidenceAttachButton;

  /// No description provided for @evidenceAttachedCount.
  ///
  /// In en, this message translates to:
  /// **'{count} evidence file(s) attached'**
  String evidenceAttachedCount(int count);

  /// No description provided for @evidencePreviewButton.
  ///
  /// In en, this message translates to:
  /// **'Preview'**
  String get evidencePreviewButton;

  /// No description provided for @evidenceDeleteButton.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get evidenceDeleteButton;

  /// No description provided for @evidencePreviewDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'Evidence Preview'**
  String get evidencePreviewDialogTitle;

  /// No description provided for @evidencePreviewReadyNotice.
  ///
  /// In en, this message translates to:
  /// **'Secure signed preview ready (expires in 5 min)'**
  String get evidencePreviewReadyNotice;

  /// No description provided for @evidenceFileTooLargeError.
  ///
  /// In en, this message translates to:
  /// **'File exceeds 5 MB limit.'**
  String get evidenceFileTooLargeError;

  /// No description provided for @evidenceUnsupportedTypeError.
  ///
  /// In en, this message translates to:
  /// **'Only JPEG, PNG, WebP, or PDF files are allowed.'**
  String get evidenceUnsupportedTypeError;

  /// No description provided for @evidenceItemLabel.
  ///
  /// In en, this message translates to:
  /// **'Evidence #{index} ({mimeType}, {sizeKb} KB)'**
  String evidenceItemLabel(int index, String mimeType, int sizeKb);

  /// No description provided for @verifiedReviewTitle.
  ///
  /// In en, this message translates to:
  /// **'Leave Verified Review'**
  String get verifiedReviewTitle;

  /// No description provided for @reviewRatingLabel.
  ///
  /// In en, this message translates to:
  /// **'Rating (1–5 stars)'**
  String get reviewRatingLabel;

  /// No description provided for @reviewCommentLabel.
  ///
  /// In en, this message translates to:
  /// **'Comment (optional)'**
  String get reviewCommentLabel;

  /// No description provided for @submitReviewButton.
  ///
  /// In en, this message translates to:
  /// **'Submit Review'**
  String get submitReviewButton;

  /// No description provided for @reviewSubmittedNotice.
  ///
  /// In en, this message translates to:
  /// **'Thank you! Your verified review has been submitted.'**
  String get reviewSubmittedNotice;

  /// No description provided for @reviewBlockedByComplaintNotice.
  ///
  /// In en, this message translates to:
  /// **'Reviews are paused while a complaint is open.'**
  String get reviewBlockedByComplaintNotice;

  /// No description provided for @sellerComplaintSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Dispute & Complaint Status'**
  String get sellerComplaintSectionTitle;

  /// No description provided for @sellerRespondComplaintButton.
  ///
  /// In en, this message translates to:
  /// **'Respond to Complaint'**
  String get sellerRespondComplaintButton;

  /// No description provided for @sellerComplaintIdLabel.
  ///
  /// In en, this message translates to:
  /// **'Complaint ID'**
  String get sellerComplaintIdLabel;

  /// No description provided for @sellerComplaintResponseLabel.
  ///
  /// In en, this message translates to:
  /// **'Your Response'**
  String get sellerComplaintResponseLabel;

  /// No description provided for @sellerSubmitResponseButton.
  ///
  /// In en, this message translates to:
  /// **'Submit Response'**
  String get sellerSubmitResponseButton;

  /// No description provided for @sellerResponseSubmittedNotice.
  ///
  /// In en, this message translates to:
  /// **'Seller response submitted.'**
  String get sellerResponseSubmittedNotice;

  /// No description provided for @notificationsTitle.
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get notificationsTitle;

  /// No description provided for @notificationsEmpty.
  ///
  /// In en, this message translates to:
  /// **'No notifications yet.'**
  String get notificationsEmpty;

  /// No description provided for @notificationsMarkAllRead.
  ///
  /// In en, this message translates to:
  /// **'Mark all read'**
  String get notificationsMarkAllRead;

  /// No description provided for @notificationsLoadMore.
  ///
  /// In en, this message translates to:
  /// **'Load more'**
  String get notificationsLoadMore;

  /// No description provided for @notificationsCustomerRole.
  ///
  /// In en, this message translates to:
  /// **'Customer'**
  String get notificationsCustomerRole;

  /// No description provided for @notificationsSellerRole.
  ///
  /// In en, this message translates to:
  /// **'Seller'**
  String get notificationsSellerRole;

  /// No description provided for @notificationsTooltip.
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get notificationsTooltip;

  /// No description provided for @choosePhotoSourceTitle.
  ///
  /// In en, this message translates to:
  /// **'Choose Photo Source'**
  String get choosePhotoSourceTitle;

  /// No description provided for @takePhotoCamera.
  ///
  /// In en, this message translates to:
  /// **'Take Photo (Camera)'**
  String get takePhotoCamera;

  /// No description provided for @chooseFromGallery.
  ///
  /// In en, this message translates to:
  /// **'Choose from Gallery'**
  String get chooseFromGallery;

  /// No description provided for @docTypeShopfront.
  ///
  /// In en, this message translates to:
  /// **'Shop Photo (Recommended)'**
  String get docTypeShopfront;

  /// No description provided for @docTypeUtilityBill.
  ///
  /// In en, this message translates to:
  /// **'Shop Utility Bill'**
  String get docTypeUtilityBill;

  /// No description provided for @docTypeCnicFront.
  ///
  /// In en, this message translates to:
  /// **'CNIC Front (Optional)'**
  String get docTypeCnicFront;

  /// No description provided for @docTypeCnicBack.
  ///
  /// In en, this message translates to:
  /// **'CNIC Back (Optional)'**
  String get docTypeCnicBack;

  /// No description provided for @docTypeOther.
  ///
  /// In en, this message translates to:
  /// **'Other Document'**
  String get docTypeOther;

  /// No description provided for @shopAddressTooShortError.
  ///
  /// In en, this message translates to:
  /// **'Please enter a complete shop address (at least 5 characters).'**
  String get shopAddressTooShortError;

  /// No description provided for @sellerDispatchConfirmBody.
  ///
  /// In en, this message translates to:
  /// **'Confirm dispatching this order for delivery?'**
  String get sellerDispatchConfirmBody;

  /// No description provided for @profileMenuTitle.
  ///
  /// In en, this message translates to:
  /// **'My Profile'**
  String get profileMenuTitle;

  /// No description provided for @profileTitle.
  ///
  /// In en, this message translates to:
  /// **'Profile & Settings'**
  String get profileTitle;

  /// No description provided for @profileSavedSuccess.
  ///
  /// In en, this message translates to:
  /// **'Profile updated.'**
  String get profileSavedSuccess;

  /// No description provided for @savedAddressesTitle.
  ///
  /// In en, this message translates to:
  /// **'Saved Addresses'**
  String get savedAddressesTitle;

  /// No description provided for @noSavedAddresses.
  ///
  /// In en, this message translates to:
  /// **'No saved addresses yet.'**
  String get noSavedAddresses;

  /// No description provided for @helpSupportMenuTitle.
  ///
  /// In en, this message translates to:
  /// **'Help & Support'**
  String get helpSupportMenuTitle;

  /// No description provided for @helpSupportTitle.
  ///
  /// In en, this message translates to:
  /// **'Help & Support'**
  String get helpSupportTitle;

  /// No description provided for @helpFaq1Q.
  ///
  /// In en, this message translates to:
  /// **'How do I pay for my order?'**
  String get helpFaq1Q;

  /// No description provided for @helpFaq1A.
  ///
  /// In en, this message translates to:
  /// **'All orders on Sabzi Wala are Cash on Delivery (COD). Pay the rider or shopkeeper in cash when you receive your fresh produce.'**
  String get helpFaq1A;

  /// No description provided for @helpFaq2Q.
  ///
  /// In en, this message translates to:
  /// **'What if an item is damaged or missing?'**
  String get helpFaq2Q;

  /// No description provided for @helpFaq2A.
  ///
  /// In en, this message translates to:
  /// **'Open your delivered order within 2 hours and tap File Complaint or Report COD Discrepancy. Our team will review it promptly.'**
  String get helpFaq2A;

  /// No description provided for @helpFaq3Q.
  ///
  /// In en, this message translates to:
  /// **'How do I become a verified seller?'**
  String get helpFaq3Q;

  /// No description provided for @helpFaq3A.
  ///
  /// In en, this message translates to:
  /// **'Switch to Seller Mode from the menu, fill in your shop details, and upload a clear photo of your shopfront. Our team reviews applications quickly.'**
  String get helpFaq3A;

  /// No description provided for @helpSupportContactTitle.
  ///
  /// In en, this message translates to:
  /// **'Contact Support'**
  String get helpSupportContactTitle;

  /// No description provided for @helpSupportContactBody.
  ///
  /// In en, this message translates to:
  /// **'Phone / WhatsApp: +92 300 0000000\nEmail: support@sabziwala.pk\nHours: 8:00 AM – 10:00 PM (PKT)'**
  String get helpSupportContactBody;

  /// No description provided for @themeSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Appearance'**
  String get themeSectionTitle;

  /// No description provided for @themeSystemOption.
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get themeSystemOption;

  /// No description provided for @themeLightOption.
  ///
  /// In en, this message translates to:
  /// **'Light'**
  String get themeLightOption;

  /// No description provided for @themeDarkOption.
  ///
  /// In en, this message translates to:
  /// **'Dark'**
  String get themeDarkOption;

  /// No description provided for @codPickupOnlyTitle.
  ///
  /// In en, this message translates to:
  /// **'Pickup Only Account'**
  String get codPickupOnlyTitle;

  /// No description provided for @codPickupOnlyBody.
  ///
  /// In en, this message translates to:
  /// **'Delivery is temporarily disabled due to {count} recent refused deliveries. Switch to Pickup to place this order.'**
  String codPickupOnlyBody(int count);

  /// No description provided for @switchToPickupButton.
  ///
  /// In en, this message translates to:
  /// **'Switch to Pickup'**
  String get switchToPickupButton;

  /// No description provided for @codCapExceededTitle.
  ///
  /// In en, this message translates to:
  /// **'COD Limit Exceeded'**
  String get codCapExceededTitle;

  /// No description provided for @codCapExceededBody.
  ///
  /// In en, this message translates to:
  /// **'Your current COD limit is {maxCod}, while this order total is {total}. Please reduce items or split your order.'**
  String codCapExceededBody(String maxCod, String total);

  /// No description provided for @buyerTrustTrusted.
  ///
  /// In en, this message translates to:
  /// **'Trusted Buyer • {orders} orders'**
  String buyerTrustTrusted(int orders);

  /// No description provided for @buyerTrustNew.
  ///
  /// In en, this message translates to:
  /// **'New Buyer — call to confirm'**
  String get buyerTrustNew;

  /// No description provided for @buyerTrustWatchlist.
  ///
  /// In en, this message translates to:
  /// **'{strikes} recent refusal(s)'**
  String buyerTrustWatchlist(int strikes);

  /// No description provided for @buyerTrustPickupOnly.
  ///
  /// In en, this message translates to:
  /// **'Pickup-Only Buyer'**
  String get buyerTrustPickupOnly;

  /// No description provided for @codTrustCardTitle.
  ///
  /// In en, this message translates to:
  /// **'COD Trust & Limit'**
  String get codTrustCardTitle;

  /// No description provided for @codTrustTierNew.
  ///
  /// In en, this message translates to:
  /// **'New'**
  String get codTrustTierNew;

  /// No description provided for @codTrustTierTrusted.
  ///
  /// In en, this message translates to:
  /// **'Trusted'**
  String get codTrustTierTrusted;

  /// No description provided for @codTrustTierWatchlist.
  ///
  /// In en, this message translates to:
  /// **'Watchlist'**
  String get codTrustTierWatchlist;

  /// No description provided for @codTrustTierPickupOnly.
  ///
  /// In en, this message translates to:
  /// **'Pickup Only'**
  String get codTrustTierPickupOnly;

  /// No description provided for @codTrustCompletedOrdersLabel.
  ///
  /// In en, this message translates to:
  /// **'Completed orders'**
  String get codTrustCompletedOrdersLabel;

  /// No description provided for @codTrustStrikesLabel.
  ///
  /// In en, this message translates to:
  /// **'30-day strikes'**
  String get codTrustStrikesLabel;

  /// No description provided for @codTrustLimitLabel.
  ///
  /// In en, this message translates to:
  /// **'COD order limit'**
  String get codTrustLimitLabel;

  /// No description provided for @codLimitPillLabel.
  ///
  /// In en, this message translates to:
  /// **'COD Limit: {limit}'**
  String codLimitPillLabel(String limit);

  /// No description provided for @codConfirmDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'Confirm COD Order'**
  String get codConfirmDialogTitle;

  /// No description provided for @codConfirmTotalEn.
  ///
  /// In en, this message translates to:
  /// **'Order total: {total} (Cash on Delivery)'**
  String codConfirmTotalEn(String total);

  /// No description provided for @codConfirmPolicyEn.
  ///
  /// In en, this message translates to:
  /// **'Fresh produce is packed on demand. Refusing COD at the doorstep adds a strike: 2 strikes = Pickup Only, 3 strikes = 7-day restriction.'**
  String get codConfirmPolicyEn;

  /// No description provided for @codConfirmTotalUr.
  ///
  /// In en, this message translates to:
  /// **'آرڈر کا کل: {total} (کیش آن ڈلیوری)'**
  String codConfirmTotalUr(String total);

  /// No description provided for @codConfirmPolicyUr.
  ///
  /// In en, this message translates to:
  /// **'تازہ سبزیاں آرڈر پر پیک کی جاتی ہیں۔ دروازے پر کیش آن ڈلیوری سے انکار پر اسٹرائیک لگتا ہے: 2 اسٹرائیکس = صرف پک اپ، 3 اسٹرائیکس = 7 دن کی پابندی۔'**
  String get codConfirmPolicyUr;

  /// No description provided for @codConfirmButton.
  ///
  /// In en, this message translates to:
  /// **'Confirm Order'**
  String get codConfirmButton;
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
