import 'json_helpers.dart';

class CartSellerSummary {
  const CartSellerSummary({
    required this.id,
    required this.shopNameEn,
    required this.shopNameUr,
    required this.verificationStatus,
    required this.pickupEnabled,
    required this.deliveryEnabled,
    required this.defaultDeliveryFeePkr,
    this.minOrderAmountPkr,
    this.maxDeliveryRadiusKm,
    required this.isCurrentlyOpen,
    this.closedReasonBadge,
  });

  final String id;
  final String shopNameEn;
  final String shopNameUr;
  final String verificationStatus;
  final bool pickupEnabled;
  final bool deliveryEnabled;
  final double defaultDeliveryFeePkr;
  final double? minOrderAmountPkr;
  final double? maxDeliveryRadiusKm;
  final bool isCurrentlyOpen;
  final String? closedReasonBadge;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  factory CartSellerSummary.fromJson(Map<String, dynamic> json) {
    return CartSellerSummary(
      id: (json['id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      verificationStatus: (json['verification_status'] as String?) ?? '',
      pickupEnabled: (json['pickup_enabled'] as bool?) ?? false,
      deliveryEnabled: (json['delivery_enabled'] as bool?) ?? false,
      defaultDeliveryFeePkr: parseDouble(json['default_delivery_fee_pkr']),
      minOrderAmountPkr: parseDoubleOrNull(json['min_order_amount_pkr']),
      maxDeliveryRadiusKm: parseDoubleOrNull(json['max_delivery_radius_km']),
      isCurrentlyOpen: (json['is_currently_open'] as bool?) ?? false,
      closedReasonBadge: json['closed_reason_badge'] as String?,
    );
  }
}

class CartItem {
  const CartItem({
    required this.listingId,
    required this.titleEn,
    required this.titleUr,
    required this.unitType,
    this.customUnitLabel,
    this.imagePath,
    required this.unitPricePkr,
    required this.quantity,
    required this.lineTotalPkr,
    required this.stockMode,
    this.stockQty,
    required this.effectiveIsAvailable,
    required this.isQuantityAvailable,
    this.unavailableReason,
  });

  final String listingId;
  final String titleEn;
  final String titleUr;
  final String unitType;
  final String? customUnitLabel;
  final String? imagePath;
  final double unitPricePkr;
  final double quantity;
  final double lineTotalPkr;
  final String stockMode;
  final double? stockQty;
  final bool effectiveIsAvailable;
  final bool isQuantityAvailable;
  final String? unavailableReason;

  String localizedTitle(String languageCode) =>
      languageCode == 'ur' && titleUr.isNotEmpty ? titleUr : titleEn;

  String get unitDisplay =>
      customUnitLabel != null && customUnitLabel!.isNotEmpty
          ? customUnitLabel!
          : unitType;

  factory CartItem.fromJson(Map<String, dynamic> json) {
    return CartItem(
      listingId: (json['listing_id'] as String?) ?? '',
      titleEn: (json['title_en'] as String?) ?? '',
      titleUr: (json['title_ur'] as String?) ?? '',
      unitType: (json['unit_type'] as String?) ?? '',
      customUnitLabel: json['custom_unit_label'] as String?,
      imagePath: json['image_path'] as String?,
      unitPricePkr: parseDouble(json['unit_price_pkr']),
      quantity: parseDouble(json['quantity']),
      lineTotalPkr: parseDouble(json['line_total_pkr']),
      stockMode: (json['stock_mode'] as String?) ?? 'UNLIMITED',
      stockQty: parseDoubleOrNull(json['stock_qty']),
      effectiveIsAvailable: (json['effective_is_available'] as bool?) ?? true,
      isQuantityAvailable: (json['is_quantity_available'] as bool?) ?? true,
      unavailableReason: json['unavailable_reason'] as String?,
    );
  }

  CartItem copyWith({
    double? quantity,
    double? lineTotalPkr,
    bool? effectiveIsAvailable,
    bool? isQuantityAvailable,
    String? unavailableReason,
  }) {
    final nextQty = quantity ?? this.quantity;
    return CartItem(
      listingId: listingId,
      titleEn: titleEn,
      titleUr: titleUr,
      unitType: unitType,
      customUnitLabel: customUnitLabel,
      imagePath: imagePath,
      unitPricePkr: unitPricePkr,
      quantity: nextQty,
      lineTotalPkr: lineTotalPkr ?? (unitPricePkr * nextQty),
      stockMode: stockMode,
      stockQty: stockQty,
      effectiveIsAvailable: effectiveIsAvailable ?? this.effectiveIsAvailable,
      isQuantityAvailable: isQuantityAvailable ?? this.isQuantityAvailable,
      unavailableReason: unavailableReason ?? this.unavailableReason,
    );
  }
}

class CartDeliveryEligibility {
  const CartDeliveryEligibility({
    required this.addressId,
    required this.deliveryEligible,
    required this.pickupEligible,
    this.deliveryFeePkr,
    this.distanceKm,
    this.ineligibleReason,
  });

  final String addressId;
  final bool deliveryEligible;
  final bool pickupEligible;
  final double? deliveryFeePkr;
  final double? distanceKm;
  final String? ineligibleReason;

  factory CartDeliveryEligibility.fromJson(Map<String, dynamic> json) {
    return CartDeliveryEligibility(
      addressId: (json['address_id'] as String?) ?? '',
      deliveryEligible: (json['delivery_eligible'] as bool?) ?? false,
      pickupEligible: (json['pickup_eligible'] as bool?) ?? false,
      deliveryFeePkr: parseDoubleOrNull(json['delivery_fee_pkr']),
      distanceKm: parseDoubleOrNull(json['distance_km']),
      ineligibleReason: json['ineligible_reason'] as String?,
    );
  }
}

class Cart {
  const Cart({
    this.cartId,
    this.seller,
    this.fulfilmentType,
    this.items = const [],
    this.itemsSubtotalPkr = 0,
    this.deliveryFeePkr,
    this.platformFeePkr = 0,
    this.estimatedTotalPkr = 0,
    this.minOrderAmountPkr,
    this.meetsMinOrder = true,
    this.hasUnavailableItems = false,
    this.deliveryEligibility,
  });

  final String? cartId;
  final CartSellerSummary? seller;
  final String? fulfilmentType;
  final List<CartItem> items;
  final double itemsSubtotalPkr;
  final double? deliveryFeePkr;
  final double platformFeePkr;
  final double estimatedTotalPkr;
  final double? minOrderAmountPkr;
  final bool meetsMinOrder;
  final bool hasUnavailableItems;
  final CartDeliveryEligibility? deliveryEligibility;

  bool get isEmpty => items.isEmpty;

  factory Cart.fromJson(Map<String, dynamic> json) {
    final sellerRaw = json['seller'];
    final itemsRaw = (json['items'] as List<dynamic>?) ?? const [];
    final eligRaw = json['delivery_eligibility'];
    return Cart(
      cartId: json['cart_id'] as String?,
      seller: sellerRaw is Map<String, dynamic>
          ? CartSellerSummary.fromJson(sellerRaw)
          : null,
      fulfilmentType: json['fulfilment_type'] as String?,
      items: itemsRaw
          .whereType<Map<String, dynamic>>()
          .map(CartItem.fromJson)
          .toList(),
      itemsSubtotalPkr: parseDouble(json['items_subtotal_pkr']),
      deliveryFeePkr: parseDoubleOrNull(json['delivery_fee_pkr']),
      platformFeePkr: parseDouble(json['platform_fee_pkr']),
      estimatedTotalPkr: parseDouble(json['estimated_total_pkr']),
      minOrderAmountPkr: parseDoubleOrNull(json['min_order_amount_pkr']),
      meetsMinOrder: (json['meets_min_order'] as bool?) ?? true,
      hasUnavailableItems: (json['has_unavailable_items'] as bool?) ?? false,
      deliveryEligibility: eligRaw is Map<String, dynamic>
          ? CartDeliveryEligibility.fromJson(eligRaw)
          : null,
    );
  }

  Cart copyWith({
    String? cartId,
    CartSellerSummary? seller,
    String? fulfilmentType,
    List<CartItem>? items,
    double? itemsSubtotalPkr,
    double? deliveryFeePkr,
    double? platformFeePkr,
    double? estimatedTotalPkr,
    double? minOrderAmountPkr,
    bool? meetsMinOrder,
    bool? hasUnavailableItems,
    CartDeliveryEligibility? deliveryEligibility,
  }) {
    return Cart(
      cartId: cartId ?? this.cartId,
      seller: seller ?? this.seller,
      fulfilmentType: fulfilmentType ?? this.fulfilmentType,
      items: items ?? this.items,
      itemsSubtotalPkr: itemsSubtotalPkr ?? this.itemsSubtotalPkr,
      deliveryFeePkr: deliveryFeePkr ?? this.deliveryFeePkr,
      platformFeePkr: platformFeePkr ?? this.platformFeePkr,
      estimatedTotalPkr: estimatedTotalPkr ?? this.estimatedTotalPkr,
      minOrderAmountPkr: minOrderAmountPkr ?? this.minOrderAmountPkr,
      meetsMinOrder: meetsMinOrder ?? this.meetsMinOrder,
      hasUnavailableItems: hasUnavailableItems ?? this.hasUnavailableItems,
      deliveryEligibility: deliveryEligibility ?? this.deliveryEligibility,
    );
  }
}

class CartConflict {
  const CartConflict({
    required this.listingId,
    required this.quantity,
    required this.message,
    this.fulfilmentType,
    this.confirmSellerSwitch = false,
    this.existingSellerName,
  });

  final String listingId;
  final double quantity;
  final String message;
  final String? fulfilmentType;
  final bool confirmSellerSwitch;
  final String? existingSellerName;
}

class GuestCartItem {
  const GuestCartItem({
    required this.listingId,
    required this.sellerId,
    required this.shopNameEn,
    required this.shopNameUr,
    required this.titleEn,
    required this.titleUr,
    required this.unitType,
    this.customUnitLabel,
    required this.unitPricePkr,
    required this.quantity,
    this.stockMode = 'UNLIMITED',
    this.stockQty,
  });

  final String listingId;
  final String sellerId;
  final String shopNameEn;
  final String shopNameUr;
  final String titleEn;
  final String titleUr;
  final String unitType;
  final String? customUnitLabel;
  final double unitPricePkr;
  final double quantity;
  final String stockMode;
  final double? stockQty;

  double get lineTotalPkr => unitPricePkr * quantity;

  String localizedTitle(String languageCode) =>
      languageCode == 'ur' && titleUr.isNotEmpty ? titleUr : titleEn;

  String localizedShopName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  String get unitDisplay =>
      customUnitLabel != null && customUnitLabel!.isNotEmpty
          ? customUnitLabel!
          : unitType;

  GuestCartItem copyWith({double? quantity}) {
    return GuestCartItem(
      listingId: listingId,
      sellerId: sellerId,
      shopNameEn: shopNameEn,
      shopNameUr: shopNameUr,
      titleEn: titleEn,
      titleUr: titleUr,
      unitType: unitType,
      customUnitLabel: customUnitLabel,
      unitPricePkr: unitPricePkr,
      quantity: quantity ?? this.quantity,
      stockMode: stockMode,
      stockQty: stockQty,
    );
  }
}

class CartMergeSkippedItem {
  const CartMergeSkippedItem({
    required this.listingId,
    required this.reason,
  });

  final String listingId;
  final String reason;

  factory CartMergeSkippedItem.fromJson(Map<String, dynamic> json) {
    return CartMergeSkippedItem(
      listingId: (json['listing_id'] as String?) ?? '',
      reason: (json['reason'] as String?) ?? '',
    );
  }
}

class CartMergeWarning {
  const CartMergeWarning({
    required this.code,
    required this.listingId,
    required this.requestedQuantity,
    required this.appliedQuantity,
    required this.message,
  });

  final String code;
  final String listingId;
  final double requestedQuantity;
  final double appliedQuantity;
  final String message;

  factory CartMergeWarning.fromJson(Map<String, dynamic> json) {
    return CartMergeWarning(
      code: (json['code'] as String?) ?? '',
      listingId: (json['listing_id'] as String?) ?? '',
      requestedQuantity: parseDouble(json['requested_quantity']),
      appliedQuantity: parseDouble(json['applied_quantity']),
      message: (json['message'] as String?) ?? '',
    );
  }
}

class CartMergeResponse {
  const CartMergeResponse({
    required this.cart,
    this.skippedItems = const [],
    this.warnings = const [],
  });

  final Cart cart;
  final List<CartMergeSkippedItem> skippedItems;
  final List<CartMergeWarning> warnings;

  factory CartMergeResponse.fromJson(Map<String, dynamic> json) {
    final cartRaw = json['cart'];
    final skippedRaw = (json['skipped_items'] as List<dynamic>?) ?? const [];
    final warningsRaw = (json['warnings'] as List<dynamic>?) ?? const [];
    return CartMergeResponse(
      cart: cartRaw is Map<String, dynamic>
          ? Cart.fromJson(cartRaw)
          : const Cart(),
      skippedItems: skippedRaw
          .whereType<Map<String, dynamic>>()
          .map(CartMergeSkippedItem.fromJson)
          .toList(),
      warnings: warningsRaw
          .whereType<Map<String, dynamic>>()
          .map(CartMergeWarning.fromJson)
          .toList(),
    );
  }
}
