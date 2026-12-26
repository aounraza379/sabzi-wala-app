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
  String get appTagline => 'Fresh Vegetables from Local Shops';

  @override
  String get showPasswordTooltip => 'Show password';

  @override
  String get hidePasswordTooltip => 'Hide password';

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
      'Fresh vegetables from verified Faisalabad sellers, delivered to your door.';

  @override
  String get sellerHomeTitle => 'Seller Dashboard';

  @override
  String get sellerHomeSubtitle =>
      'Your verified shop is active. Manage listings, availability, and orders.';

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
  String get temporarilyClosedBadge => 'Temporarily Closed';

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
  String get landmarkField => 'Nearby Famous Place (Optional)';

  @override
  String get landmarkHint => 'e.g. Near D-Ground Park or Jamia Masjid';

  @override
  String get saveAddressButton => 'Save Address';

  @override
  String get editAddressButton => 'Edit Address';

  @override
  String get deleteAddressButton => 'Delete Address';

  @override
  String get deleteAddressConfirmTitle => 'Delete this address?';

  @override
  String get deleteAddressConfirmBody =>
      'This saved address will be removed from your account.';

  @override
  String get addressSavedSuccess => 'Address saved.';

  @override
  String get addressDeletedSuccess => 'Address deleted.';

  @override
  String get contactPhoneLabel => 'Contact Phone (Pakistan)';

  @override
  String get phoneHint => '03001234567 or +923001234567';

  @override
  String get invalidPhoneError =>
      'Enter a valid Pakistan mobile number (e.g. 03001234567)';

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

  @override
  String get sellerTabOrders => 'Orders';

  @override
  String get sellerTabCatalogue => 'Catalogue';

  @override
  String get sellerTabSetup => 'Shop Setup';

  @override
  String get sellerAdditionalDocsTitle => 'Verification Pending';

  @override
  String get sellerAdditionalDocsSubtitle =>
      'Your shop application is under review. You can upload additional verification documents if needed.';

  @override
  String get sellerSubmitAdditionalDocs => 'Submit Additional Documents';

  @override
  String get sellerCityLabel => 'City';

  @override
  String get sellerAreaLabel => 'Area';

  @override
  String get sellerShopNameEnLabel => 'Shop Name (English)';

  @override
  String get sellerShopNameUrLabel => 'Shop Name (Urdu)';

  @override
  String get sellerOwnerNameLabel => 'Owner Full Name';

  @override
  String get sellerContactPhoneLabel => 'Contact Phone';

  @override
  String get sellerShopAddressLabel => 'Shop Address';

  @override
  String get sellerLatLabel => 'Latitude';

  @override
  String get sellerLngLabel => 'Longitude';

  @override
  String get sellerPickupEnabled => 'Pickup Enabled';

  @override
  String get sellerDeliveryEnabled => 'Delivery Enabled';

  @override
  String get sellerMaxRadiusLabel => 'Max Delivery Radius (km)';

  @override
  String get sellerDefaultDeliveryFeeLabel => 'Default Delivery Fee (PKR)';

  @override
  String get sellerMinOrderAmountLabel => 'Min Order Amount (PKR)';

  @override
  String get sellerRequestReasonLabel => 'Notes / Request Reason (optional)';

  @override
  String get sellerUploadDocument => 'Add Document';

  @override
  String get sellerDocTypeLabel => 'Document Type';

  @override
  String sellerUploadedDocsCount(int count) {
    return '$count document(s) uploaded';
  }

  @override
  String get sellerSubmitOnboarding => 'Submit Shop Application';

  @override
  String get sellerOnboardingSubmitted =>
      'Application submitted! Verification is pending.';

  @override
  String get sellerAdditionalDocsSubmitted => 'Additional documents submitted.';

  @override
  String get sellerNeedAtLeastOneDoc =>
      'Please upload at least one verification document.';

  @override
  String get sellerSaveProfile => 'Save Shop Profile';

  @override
  String get sellerProfileSaved => 'Shop profile saved.';

  @override
  String get sellerAvailabilityTitle => 'Shop Availability';

  @override
  String get sellerManuallyOpen => 'Shop Manually Open';

  @override
  String get sellerTempClosedUntilLabel => 'Temp Closed Reason';

  @override
  String get sellerCloseFor2Hours => 'Temp Close (2h)';

  @override
  String get sellerClearTempClose => 'Reopen Now';

  @override
  String get sellerVacationStartLabel => 'Vacation Start (YYYY-MM-DD)';

  @override
  String get sellerVacationEndLabel => 'Vacation End (YYYY-MM-DD)';

  @override
  String get sellerSaveAvailability => 'Save Availability';

  @override
  String get sellerOpeningHoursTitle => 'Opening Hours';

  @override
  String get sellerSaveOpeningHours => 'Save Opening Hours';

  @override
  String get sellerAddSlot => 'Add Slot';

  @override
  String get sellerServiceAreasTitle => 'Service Areas';

  @override
  String get sellerSaveServiceAreas => 'Save Service Areas';

  @override
  String get sellerFeeOverrideLabel => 'Fee Override (PKR)';

  @override
  String get sellerCategoriesTitle => 'Shop Categories';

  @override
  String get sellerAddCategory => 'Add Category';

  @override
  String get sellerCategoryNameEn => 'Category Name (EN)';

  @override
  String get sellerCategoryNameUr => 'Category Name (UR)';

  @override
  String get sellerGlobalProductsTitle => 'Global Product Catalogue';

  @override
  String get sellerSearchGlobalProducts => 'Search global products...';

  @override
  String get sellerImportProduct => 'Import';

  @override
  String get sellerSuggestGlobalProduct => 'Suggest New Product';

  @override
  String get sellerListingsTitle => 'My Listings';

  @override
  String get sellerAddListing => 'Add Listing';

  @override
  String get sellerTitleEnLabel => 'Item Name';

  @override
  String get sellerTitleUrLabel => 'Urdu Name (Optional)';

  @override
  String get sellerPricePkrLabel => 'Price (PKR)';

  @override
  String get sellerUnitTypeLabel => 'Unit Type';

  @override
  String get sellerCustomUnitLabel => 'Custom Unit Label';

  @override
  String get sellerStockModeLabel => 'Stock Mode';

  @override
  String get stockModeCountLabel => 'Count Stock (e.g. 50 kg)';

  @override
  String get stockModeToggleLabel => 'Just Available / Out of Stock';

  @override
  String stockLeftLabel(String qty, String unit) {
    return '$qty $unit left';
  }

  @override
  String get inStockBadge => 'In Stock';

  @override
  String get outOfStockStatusBadge => 'Out of Stock';

  @override
  String get sellerStockQtyLabel => 'Stock Quantity';

  @override
  String get sellerAvailableToggle => 'Available for Sale';

  @override
  String get sellerAcknowledgeUpdate => 'Update from Global';

  @override
  String get sellerUnresolvedReservationsTitle => 'Cannot Change Stock Mode';

  @override
  String get sellerUnresolvedReservationsBody =>
      'This listing has active order reservations. Complete or resolve pending orders before switching between NUMERICAL and TOGGLE stock mode.';

  @override
  String get sellerOrderTabNew => 'New';

  @override
  String get sellerOrderTabPreparing => 'Preparing';

  @override
  String get sellerOrderTabDispatchReady => 'Ready / Out';

  @override
  String get sellerOrderTabCompleted => 'Completed';

  @override
  String get sellerOrderTabCancelled => 'Cancelled';

  @override
  String get sellerNoOrdersInTab => 'No orders in this tab.';

  @override
  String get sellerAcceptOrder => 'Accept Order';

  @override
  String get sellerRejectOrder => 'Reject Order';

  @override
  String get sellerEtaMinutesLabel => 'ETA (minutes, optional)';

  @override
  String get sellerRejectReasonLabel => 'Rejection Reason';

  @override
  String get sellerStartPreparing => 'Start Preparing';

  @override
  String get sellerReadyForPickup => 'Ready for Pickup';

  @override
  String get sellerDispatchOrder => 'Dispatch Order';

  @override
  String get sellerRevisedEtaLabel => 'Revised ETA (minutes, optional)';

  @override
  String get sellerPrepCancelRespondTitle => 'Customer Cancellation Request';

  @override
  String get sellerAcceptCancel => 'Accept Cancel';

  @override
  String get sellerRejectCancel => 'Reject Cancel';

  @override
  String get sellerEmergencyCancel => 'Emergency Cancel';

  @override
  String get sellerUnavailableItems => 'Mark Unavailable Items';

  @override
  String get sellerHandoverSectionTitle => 'Handover & COD Check';

  @override
  String get sellerCashReceivedLabel => 'Cash Received';

  @override
  String get sellerCollectedCashLabel => 'Collected Cash (PKR)';

  @override
  String get sellerDiscrepancyNoteLabel => 'Discrepancy Note (if short/over)';

  @override
  String get sellerConfirmHandover => 'Complete Handover';

  @override
  String get sellerFailedHandover => 'Report Failed Handover';

  @override
  String get sellerFailedReasonLabel => 'Failure Reason';

  @override
  String get sellerRestoreStockToggle => 'Restore Stock';

  @override
  String get sellerNoteLabel => 'Note';

  @override
  String get commonCancel => 'Cancel';

  @override
  String get commonSave => 'Save';

  @override
  String get commonClose => 'Close';

  @override
  String get commonFieldRequired => 'Required';

  @override
  String get disputesSectionTitle => 'Disputes & Issues';

  @override
  String get issueWindowActiveNotice => '2-hour issue window is active';

  @override
  String get issueWindowExpiredNotice => 'Issue window has ended';

  @override
  String get fileComplaintButton => 'File Complaint';

  @override
  String get complaintTypeLabel => 'Complaint Type';

  @override
  String get complaintDescriptionLabel => 'Describe the issue';

  @override
  String get submitComplaintButton => 'Submit Complaint';

  @override
  String get complaintFiledTitle => 'Complaint Filed';

  @override
  String get complaintOpenNotice =>
      'An open complaint is active on this order.';

  @override
  String get reportCodDiscrepancyButton => 'Report COD Discrepancy';

  @override
  String get claimedCashLabel => 'Actual Cash Paid (PKR)';

  @override
  String get codDiscrepancyDescriptionLabel => 'Explain the cash difference';

  @override
  String get submitCodDiscrepancyButton => 'Submit Discrepancy';

  @override
  String get codDiscrepancyTitle => 'COD Discrepancy';

  @override
  String get addCustomerNoteButton => 'Add Customer Note';

  @override
  String get customerNoteLabel => 'Your Note';

  @override
  String get submitCustomerNoteButton => 'Submit Note';

  @override
  String get evidenceAttachButton => 'Attach Evidence (<= 5 MB)';

  @override
  String evidenceAttachedCount(int count) {
    return '$count evidence file(s) attached';
  }

  @override
  String get evidencePreviewButton => 'Preview';

  @override
  String get evidenceDeleteButton => 'Delete';

  @override
  String get evidencePreviewDialogTitle => 'Evidence Preview';

  @override
  String get evidencePreviewReadyNotice =>
      'Secure signed preview ready (expires in 5 min)';

  @override
  String get evidenceFileTooLargeError => 'File exceeds 5 MB limit.';

  @override
  String get evidenceUnsupportedTypeError =>
      'Only JPEG, PNG, WebP, or PDF files are allowed.';

  @override
  String evidenceItemLabel(int index, String mimeType, int sizeKb) {
    return 'Evidence #$index ($mimeType, $sizeKb KB)';
  }

  @override
  String get verifiedReviewTitle => 'Leave Verified Review';

  @override
  String get reviewRatingLabel => 'Rating (1–5 stars)';

  @override
  String get reviewCommentLabel => 'Comment (optional)';

  @override
  String get submitReviewButton => 'Submit Review';

  @override
  String get reviewSubmittedNotice =>
      'Thank you! Your verified review has been submitted.';

  @override
  String get reviewBlockedByComplaintNotice =>
      'Reviews are paused while a complaint is open.';

  @override
  String get sellerComplaintSectionTitle => 'Dispute & Complaint Status';

  @override
  String get sellerRespondComplaintButton => 'Respond to Complaint';

  @override
  String get sellerComplaintIdLabel => 'Complaint ID';

  @override
  String get sellerComplaintResponseLabel => 'Your Response';

  @override
  String get sellerSubmitResponseButton => 'Submit Response';

  @override
  String get sellerResponseSubmittedNotice => 'Seller response submitted.';

  @override
  String get notificationsTitle => 'Notifications';

  @override
  String get notificationsEmpty => 'No notifications yet.';

  @override
  String get notificationsMarkAllRead => 'Mark all read';

  @override
  String get notificationsLoadMore => 'Load more';

  @override
  String get notificationsCustomerRole => 'Customer';

  @override
  String get notificationsSellerRole => 'Seller';

  @override
  String get notificationsTooltip => 'Notifications';

  @override
  String get choosePhotoSourceTitle => 'Choose Photo Source';

  @override
  String get takePhotoCamera => 'Take Photo (Camera)';

  @override
  String get chooseFromGallery => 'Choose from Gallery';

  @override
  String get docTypeShopfront => 'Shop Photo (Recommended)';

  @override
  String get docTypeUtilityBill => 'Shop Utility Bill';

  @override
  String get docTypeCnicFront => 'CNIC Front (Optional)';

  @override
  String get docTypeCnicBack => 'CNIC Back (Optional)';

  @override
  String get docTypeOther => 'Other Document';

  @override
  String get shopAddressTooShortError =>
      'Please enter a complete shop address (at least 5 characters).';

  @override
  String get sellerDispatchConfirmBody =>
      'Confirm dispatching this order for delivery?';

  @override
  String get profileMenuTitle => 'My Profile';

  @override
  String get profileTitle => 'Profile & Settings';

  @override
  String get profileSavedSuccess => 'Profile updated.';

  @override
  String get savedAddressesTitle => 'Saved Addresses';

  @override
  String get noSavedAddresses => 'No saved addresses yet.';

  @override
  String get helpSupportMenuTitle => 'Help & Support';

  @override
  String get helpSupportTitle => 'Help & Support';

  @override
  String get helpFaq1Q => 'How do I pay for my order?';

  @override
  String get helpFaq1A =>
      'All orders on Sabzi Wala are Cash on Delivery (COD). Pay the rider or shopkeeper in cash when you receive your fresh produce.';

  @override
  String get helpFaq2Q => 'What if an item is damaged or missing?';

  @override
  String get helpFaq2A =>
      'Open your delivered order within 2 hours and tap File Complaint or Report COD Discrepancy. Our team will review it promptly.';

  @override
  String get helpFaq3Q => 'How do I become a verified seller?';

  @override
  String get helpFaq3A =>
      'Switch to Seller Mode from the menu, fill in your shop details, and upload a clear photo of your shopfront. Our team reviews applications quickly.';

  @override
  String get helpSupportContactTitle => 'Contact Support';

  @override
  String get helpSupportContactBody =>
      'Phone / WhatsApp: +92 300 0000000\nEmail: support@sabziwala.pk\nHours: 8:00 AM – 10:00 PM (PKT)';

  @override
  String get themeSectionTitle => 'Appearance';

  @override
  String get themeSystemOption => 'System';

  @override
  String get themeLightOption => 'Light';

  @override
  String get themeDarkOption => 'Dark';

  @override
  String get codPickupOnlyTitle => 'Pickup Only Account';

  @override
  String codPickupOnlyBody(int count) {
    return 'Delivery is temporarily disabled due to $count recent refused deliveries. Switch to Pickup to place this order.';
  }

  @override
  String get switchToPickupButton => 'Switch to Pickup';

  @override
  String get codCapExceededTitle => 'COD Limit Exceeded';

  @override
  String codCapExceededBody(String maxCod, String total) {
    return 'Your current COD limit is $maxCod, while this order total is $total. Please reduce items or split your order.';
  }

  @override
  String buyerTrustTrusted(int orders) {
    return 'Trusted Buyer • $orders orders';
  }

  @override
  String get buyerTrustNew => 'New Buyer — call to confirm';

  @override
  String buyerTrustWatchlist(int strikes) {
    return '$strikes recent refusal(s)';
  }

  @override
  String get buyerTrustPickupOnly => 'Pickup-Only Buyer';

  @override
  String get codTrustCardTitle => 'COD Trust & Limit';

  @override
  String get codTrustTierNew => 'New';

  @override
  String get codTrustTierTrusted => 'Trusted';

  @override
  String get codTrustTierWatchlist => 'Watchlist';

  @override
  String get codTrustTierPickupOnly => 'Pickup Only';

  @override
  String get codTrustCompletedOrdersLabel => 'Completed orders';

  @override
  String get codTrustStrikesLabel => '30-day strikes';

  @override
  String get codTrustLimitLabel => 'COD order limit';

  @override
  String codLimitPillLabel(String limit) {
    return 'COD Limit: $limit';
  }

  @override
  String get codConfirmDialogTitle => 'Confirm COD Order';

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
  String get codConfirmButton => 'Confirm Order';
}
