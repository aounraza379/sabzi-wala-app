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

  @override
  String get discoverTab => 'Discover';

  @override
  String get cartTab => 'Cart';

  @override
  String get ordersTab => 'Orders';

  @override
  String get cityLabel => 'City';

  @override
  String get areaLabel => 'Area';

  @override
  String get allAreasLabel => 'All Areas';

  @override
  String get deliveryLabel => 'Delivery';

  @override
  String get pickupLabel => 'Pickup';

  @override
  String get cityWideLabel => 'City-wide';

  @override
  String get searchHint => 'Search shops, sabzi, aloo, pyaz...';

  @override
  String get manualLocationButton => 'Set Lat/Lng';

  @override
  String get latitudeLabel => 'Latitude';

  @override
  String get longitudeLabel => 'Longitude';

  @override
  String get snapLocationButton => 'Snap Location';

  @override
  String snappedToArea(String area) {
    return 'Snapped to $area';
  }

  @override
  String get outsideThreshold => 'Outside delivery zone threshold';

  @override
  String get openBadge => 'Open';

  @override
  String get closedBadge => 'Closed';

  @override
  String kmAway(String km) {
    return '$km km';
  }

  @override
  String deliveryFeeLabel(String fee) {
    return 'Delivery: $fee';
  }

  @override
  String get freeLabel => 'Free';

  @override
  String minOrderLabel(String amount) {
    return 'Min order: $amount';
  }

  @override
  String get noShopsFound => 'No shops found for your location and filter.';

  @override
  String get shopsSectionTitle => 'Shops';

  @override
  String get productsSectionTitle => 'Products';

  @override
  String get comparePricesButton => 'Compare Prices';

  @override
  String get listingsTab => 'Items';

  @override
  String get reviewsTab => 'Reviews';

  @override
  String get addToCartButton => 'Add';

  @override
  String get addedToCart => 'Added to cart';

  @override
  String get outOfStockBadge => 'Unavailable';

  @override
  String limitedStockLabel(String qty) {
    return 'Stock: $qty';
  }

  @override
  String get noListingsFound => 'No items available in this shop.';

  @override
  String get noReviewsFound => 'No reviews yet.';

  @override
  String get priceCompareTitle => 'Price Comparison';

  @override
  String perUnitLabel(String price, String unit) {
    return '$price / $unit';
  }

  @override
  String get cartTitle => 'Your Cart';

  @override
  String get emptyCartTitle => 'Your cart is empty';

  @override
  String get emptyCartSubtitle =>
      'Add fresh vegetables from nearby shops to get started.';

  @override
  String get clearCartButton => 'Clear Cart';

  @override
  String get sellerSwitchTitle => 'Switch Seller?';

  @override
  String get sellerSwitchMessage =>
      'Your cart already has items from another shop. Replace cart with this item?';

  @override
  String get switchSellerConfirm => 'Replace Cart';

  @override
  String get cancelButton => 'Cancel';

  @override
  String get guestCheckoutPrompt =>
      'Sign in to save your cart and place a Cash on Delivery order.';

  @override
  String get signInToCheckout => 'Sign In to Checkout';

  @override
  String get proceedToCheckout => 'Proceed to Checkout';

  @override
  String get subtotalLabel => 'Items Subtotal';

  @override
  String get platformFeeLabel => 'Platform Fee';

  @override
  String get estimatedTotalLabel => 'Estimated Total';

  @override
  String get minOrderNotMet => 'Minimum order amount not met.';

  @override
  String get unavailableItemsInCart =>
      'Some items in your cart are currently unavailable.';

  @override
  String get cartMergeWarningsTitle => 'Cart updated after sign-in';

  @override
  String get checkoutTitle => 'Checkout (COD)';

  @override
  String get deliveryAddressTitle => 'Delivery Address';

  @override
  String get addAddressButton => 'Add Address';

  @override
  String get addressLabelField => 'Label (e.g. Home)';

  @override
  String get streetAddressField => 'Street Address';

  @override
  String get landmarkField => 'Landmark (optional)';

  @override
  String get saveAddressButton => 'Save Address';

  @override
  String get contactPhoneLabel => 'Contact Phone (Pakistan)';

  @override
  String get phoneHint => '03001234567 or +923001234567';

  @override
  String get invalidPhoneError =>
      'Enter a valid Pakistani mobile number (03XXXXXXXXX or +923XXXXXXXXX).';

  @override
  String get unavailablePrefTitle => 'If an item is unavailable';

  @override
  String get prefAskMeFirst => 'Ask me first';

  @override
  String get prefRemoveRest => 'Remove & deliver rest';

  @override
  String get prefCancelOrder => 'Cancel entire order';

  @override
  String get codSummaryTitle => 'Cash on Delivery Summary';

  @override
  String get placeOrderButton => 'Place COD Order';

  @override
  String get orderPlacedSuccess => 'Order placed successfully!';

  @override
  String get selectAddressError => 'Please select or add a delivery address.';

  @override
  String get activeOrdersTab => 'Active';

  @override
  String get orderHistoryTab => 'History';

  @override
  String get noOrdersFound => 'No orders found.';

  @override
  String get orderStatusLabel => 'Order';

  @override
  String get paymentStatusLabel => 'Payment';

  @override
  String get deliveryStatusLabel => 'Delivery';

  @override
  String get orderItemsTitle => 'Order Items';

  @override
  String get statusTimelineTitle => 'Status Timeline';

  @override
  String get maskedPhoneNotice =>
      'Contact number masked until active fulfilment';

  @override
  String get cancelOrderButton => 'Cancel Order';

  @override
  String get confirmCancelTitle => 'Cancel Order?';

  @override
  String get cancelNoteHint => 'Optional reason';

  @override
  String get confirmReceivedButton => 'Confirm Received';

  @override
  String get proposalPendingTitle => 'Seller Change Proposal (OP-05)';

  @override
  String get approveProposalButton => 'Approve';

  @override
  String get rejectProposalButton => 'Reject';

  @override
  String get pickupCodeLabel => 'Pickup Code';
}
