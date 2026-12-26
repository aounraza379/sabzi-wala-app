import 'dart:typed_data';

import 'auth_me.dart';
import 'json_helpers.dart';
import 'order.dart';

export 'dispute.dart' show CodDiscrepancySummary;

enum SellerOrderTab {
  newOrders('new'),
  preparing('preparing'),
  dispatchReady('dispatch_ready'),
  completed('completed'),
  cancelled('cancelled');

  const SellerOrderTab(this.apiValue);
  final String apiValue;
}

class VerificationUploadUrl {
  const VerificationUploadUrl({
    required this.bucket,
    required this.storagePath,
    required this.uploadUrl,
    this.token,
    required this.expiresInSeconds,
  });

  final String bucket;
  final String storagePath;
  final String uploadUrl;
  final String? token;
  final int expiresInSeconds;

  factory VerificationUploadUrl.fromJson(Map<String, dynamic> json) {
    return VerificationUploadUrl(
      bucket: (json['bucket'] as String?) ?? '',
      storagePath: (json['storage_path'] as String?) ?? '',
      uploadUrl: (json['upload_url'] as String?) ?? '',
      token: json['token'] as String?,
      expiresInSeconds: parseIntSafe(json['expires_in_seconds'], 600),
    );
  }
}

class VerificationDocumentInput {
  const VerificationDocumentInput({
    required this.docType,
    required this.storagePath,
    required this.mimeType,
    required this.fileSizeBytes,
    this.previewBytes,
  });

  final String docType;
  final String storagePath;
  final String mimeType;
  final int fileSizeBytes;
  final Uint8List? previewBytes;

  Map<String, dynamic> toJson() => {
        'doc_type': docType,
        'storage_path': storagePath,
        'mime_type': mimeType,
        'file_size_bytes': fileSizeBytes,
      };
}

class VerificationDocumentItem {
  const VerificationDocumentItem({
    required this.id,
    required this.docType,
    required this.storagePath,
    required this.mimeType,
    required this.fileSizeBytes,
    required this.createdAt,
  });

  final String id;
  final String docType;
  final String storagePath;
  final String mimeType;
  final int fileSizeBytes;
  final DateTime createdAt;

  factory VerificationDocumentItem.fromJson(Map<String, dynamic> json) {
    return VerificationDocumentItem(
      id: (json['id'] as String?) ?? '',
      docType: (json['doc_type'] as String?) ?? '',
      storagePath: (json['storage_path'] as String?) ?? '',
      mimeType: (json['mime_type'] as String?) ?? '',
      fileSizeBytes: parseIntSafe(json['file_size_bytes']),
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class VerificationRequestSummary {
  const VerificationRequestSummary({
    required this.id,
    required this.verificationTier,
    required this.status,
    this.requestReason,
    this.adminNotes,
    this.reviewedAt,
    required this.createdAt,
    required this.documents,
  });

  final String id;
  final String verificationTier;
  final String status;
  final String? requestReason;
  final String? adminNotes;
  final DateTime? reviewedAt;
  final DateTime createdAt;
  final List<VerificationDocumentItem> documents;

  factory VerificationRequestSummary.fromJson(Map<String, dynamic> json) {
    final rawDocs = (json['documents'] as List<dynamic>?) ?? const [];
    return VerificationRequestSummary(
      id: (json['id'] as String?) ?? '',
      verificationTier: (json['verification_tier'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      requestReason: json['request_reason'] as String?,
      adminNotes: json['admin_notes'] as String?,
      reviewedAt: parseDateTimeOrNull(json['reviewed_at']),
      createdAt: parseDateTime(json['created_at']),
      documents: rawDocs
          .whereType<Map<String, dynamic>>()
          .map(VerificationDocumentItem.fromJson)
          .toList(),
    );
  }
}

class SellerOpeningHour {
  const SellerOpeningHour({
    this.id = '',
    required this.dayOfWeek,
    required this.openTime,
    required this.closeTime,
  });

  final String id;
  final int dayOfWeek;
  final String openTime;
  final String closeTime;

  factory SellerOpeningHour.fromJson(Map<String, dynamic> json) {
    return SellerOpeningHour(
      id: (json['id'] as String?) ?? '',
      dayOfWeek: parseIntSafe(json['day_of_week']),
      openTime: _normalizeTime((json['open_time'] as String?) ?? '08:00:00'),
      closeTime: _normalizeTime((json['close_time'] as String?) ?? '20:00:00'),
    );
  }

  static String _normalizeTime(String raw) {
    final parts = raw.split(':');
    if (parts.length >= 2) {
      return '${parts[0].padLeft(2, '0')}:${parts[1].padLeft(2, '0')}';
    }
    return raw;
  }

  Map<String, dynamic> toSlotJson() => {
        'day_of_week': dayOfWeek,
        'open_time': openTime.length == 5 ? '$openTime:00' : openTime,
        'close_time': closeTime.length == 5 ? '$closeTime:00' : closeTime,
      };
}

class SellerServiceArea {
  const SellerServiceArea({
    required this.areaId,
    this.areaNameEn,
    this.areaNameUr,
    this.deliveryFeeOverridePkr,
    this.createdAt,
  });

  final String areaId;
  final String? areaNameEn;
  final String? areaNameUr;
  final double? deliveryFeeOverridePkr;
  final DateTime? createdAt;

  String localizedName(String languageCode) {
    if (languageCode == 'ur' &&
        areaNameUr != null &&
        areaNameUr!.isNotEmpty) {
      return areaNameUr!;
    }
    return areaNameEn ?? areaId;
  }

  factory SellerServiceArea.fromJson(Map<String, dynamic> json) {
    return SellerServiceArea(
      areaId: (json['area_id'] as String?) ?? '',
      areaNameEn: json['area_name_en'] as String?,
      areaNameUr: json['area_name_ur'] as String?,
      deliveryFeeOverridePkr:
          parseDoubleOrNull(json['delivery_fee_override_pkr']),
      createdAt: parseDateTimeOrNull(json['created_at']),
    );
  }

  Map<String, dynamic> toInputJson() => {
        'area_id': areaId,
        'delivery_fee_override_pkr': deliveryFeeOverridePkr?.toStringAsFixed(2),
      };
}

class SellerAvailabilityState {
  const SellerAvailabilityState({
    required this.isManuallyOpen,
    this.tempClosedUntil,
    this.tempCloseReason,
    this.vacationStartDate,
    this.vacationEndDate,
  });

  final bool isManuallyOpen;
  final DateTime? tempClosedUntil;
  final String? tempCloseReason;
  final String? vacationStartDate;
  final String? vacationEndDate;

  factory SellerAvailabilityState.fromJson(Map<String, dynamic> json) {
    return SellerAvailabilityState(
      isManuallyOpen: (json['is_manually_open'] as bool?) ?? true,
      tempClosedUntil: parseDateTimeOrNull(json['temp_closed_until']),
      tempCloseReason: json['temp_close_reason'] as String?,
      vacationStartDate: json['vacation_start_date'] as String?,
      vacationEndDate: json['vacation_end_date'] as String?,
    );
  }
}

class SellerProfile {
  const SellerProfile({
    required this.sellerId,
    required this.userId,
    required this.cityId,
    required this.areaId,
    required this.shopNameEn,
    required this.shopNameUr,
    this.ownerFullName,
    this.contactPhone,
    this.shopAddress,
    this.shopImagePath,
    this.shopImageUrl,
    this.lat,
    this.lng,
    required this.verificationStatus,
    required this.pickupEnabled,
    required this.deliveryEnabled,
    this.maxDeliveryRadiusKm,
    required this.defaultDeliveryFeePkr,
    this.minOrderAmountPkr,
    required this.ratingCount,
    required this.ratingSum,
    required this.availability,
    this.latestVerificationRequest,
    required this.openingHours,
    required this.serviceAreas,
    required this.createdAt,
    required this.updatedAt,
  });

  final String sellerId;
  final String userId;
  final String cityId;
  final String areaId;
  final String shopNameEn;
  final String shopNameUr;
  final String? ownerFullName;
  final String? contactPhone;
  final String? shopAddress;
  final String? shopImagePath;
  final String? shopImageUrl;
  final double? lat;
  final double? lng;
  final String verificationStatus;
  final bool pickupEnabled;
  final bool deliveryEnabled;
  final double? maxDeliveryRadiusKm;
  final double defaultDeliveryFeePkr;
  final double? minOrderAmountPkr;
  final int ratingCount;
  final int ratingSum;
  final SellerAvailabilityState availability;
  final VerificationRequestSummary? latestVerificationRequest;
  final List<SellerOpeningHour> openingHours;
  final List<SellerServiceArea> serviceAreas;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory SellerProfile.fromJson(Map<String, dynamic> json) {
    final availMap = json['availability'] as Map<String, dynamic>?;
    final latestReq = json['latest_verification_request'] as Map<String, dynamic>?;
    final rawHours = (json['opening_hours'] as List<dynamic>?) ?? const [];
    final rawAreas = (json['service_areas'] as List<dynamic>?) ?? const [];

    return SellerProfile(
      sellerId: (json['seller_id'] as String?) ?? '',
      userId: (json['user_id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      areaId: (json['area_id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      ownerFullName: json['owner_full_name'] as String?,
      contactPhone: json['contact_phone'] as String?,
      shopAddress: json['shop_address'] as String?,
      shopImagePath: json['shop_image_path'] as String?,
      shopImageUrl: json['shop_image_url'] as String?,
      lat: parseDoubleOrNull(json['lat']),
      lng: parseDoubleOrNull(json['lng']),
      verificationStatus: (json['verification_status'] as String?) ?? '',
      pickupEnabled: (json['pickup_enabled'] as bool?) ?? true,
      deliveryEnabled: (json['delivery_enabled'] as bool?) ?? true,
      maxDeliveryRadiusKm: parseDoubleOrNull(json['max_delivery_radius_km']),
      defaultDeliveryFeePkr: parseDouble(json['default_delivery_fee_pkr']),
      minOrderAmountPkr: parseDoubleOrNull(json['min_order_amount_pkr']),
      ratingCount: parseIntSafe(json['rating_count']),
      ratingSum: parseIntSafe(json['rating_sum']),
      availability: availMap != null
          ? SellerAvailabilityState.fromJson(availMap)
          : const SellerAvailabilityState(isManuallyOpen: true),
      latestVerificationRequest: latestReq != null
          ? VerificationRequestSummary.fromJson(latestReq)
          : null,
      openingHours: rawHours
          .whereType<Map<String, dynamic>>()
          .map(SellerOpeningHour.fromJson)
          .toList(),
      serviceAreas: rawAreas
          .whereType<Map<String, dynamic>>()
          .map(SellerServiceArea.fromJson)
          .toList(),
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
    );
  }
}

class SellerCategory {
  const SellerCategory({
    required this.id,
    required this.sellerId,
    required this.nameEn,
    required this.nameUr,
    required this.displayOrder,
    required this.isActive,
    required this.createdAt,
  });

  final String id;
  final String sellerId;
  final String nameEn;
  final String nameUr;
  final int displayOrder;
  final bool isActive;
  final DateTime createdAt;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && nameUr.isNotEmpty ? nameUr : nameEn;

  factory SellerCategory.fromJson(Map<String, dynamic> json) {
    return SellerCategory(
      id: (json['id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      nameEn: (json['name_en'] as String?) ?? '',
      nameUr: (json['name_ur'] as String?) ?? '',
      displayOrder: parseIntSafe(json['display_order']),
      isActive: (json['is_active'] as bool?) ?? true,
      createdAt: parseDateTime(json['created_at']),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'seller_id': sellerId,
        'name_en': nameEn,
        'name_ur': nameUr,
        'display_order': displayOrder,
        'is_active': isActive,
        'created_at': createdAt.toUtc().toIso8601String(),
      };
}

class GlobalProduct {
  const GlobalProduct({
    required this.id,
    required this.marketplaceCategoryId,
    this.marketplaceCategoryNameEn,
    this.marketplaceCategoryNameUr,
    required this.canonicalNameEn,
    required this.canonicalNameUr,
    required this.romanUrduAliases,
    required this.defaultUnitType,
    this.referenceImagePath,
    required this.currentVersion,
    required this.updatedAt,
  });

  final String id;
  final String marketplaceCategoryId;
  final String? marketplaceCategoryNameEn;
  final String? marketplaceCategoryNameUr;
  final String canonicalNameEn;
  final String canonicalNameUr;
  final String romanUrduAliases;
  final String defaultUnitType;
  final String? referenceImagePath;
  final int currentVersion;
  final DateTime updatedAt;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && canonicalNameUr.isNotEmpty
          ? canonicalNameUr
          : canonicalNameEn;

  factory GlobalProduct.fromJson(Map<String, dynamic> json) {
    return GlobalProduct(
      id: (json['id'] as String?) ?? '',
      marketplaceCategoryId: (json['marketplace_category_id'] as String?) ?? '',
      marketplaceCategoryNameEn: json['marketplace_category_name_en'] as String?,
      marketplaceCategoryNameUr: json['marketplace_category_name_ur'] as String?,
      canonicalNameEn: (json['canonical_name_en'] as String?) ?? '',
      canonicalNameUr: (json['canonical_name_ur'] as String?) ?? '',
      romanUrduAliases: (json['roman_urdu_aliases'] as String?) ?? '',
      defaultUnitType: (json['default_unit_type'] as String?) ?? 'kg',
      referenceImagePath: json['reference_image_path'] as String?,
      currentVersion: parseIntSafe(json['current_version'], 1),
      updatedAt: parseDateTime(json['updated_at']),
    );
  }
}

class SellerListing {
  const SellerListing({
    required this.id,
    required this.sellerId,
    this.globalProductId,
    this.acknowledgedGlobalVersion,
    this.globalCurrentVersion,
    required this.hasNewerGlobalVersion,
    required this.sellerCategoryId,
    this.marketplaceCategoryId,
    required this.titleEn,
    required this.titleUr,
    this.descriptionEn,
    this.descriptionUr,
    this.imagePath,
    required this.pricePkr,
    required this.unitType,
    this.customUnitLabel,
    this.normalizedBaseUnit,
    this.normalizedUnitPricePkr,
    required this.stockMode,
    this.stockQty,
    required this.sellerIsAvailable,
    required this.effectiveIsAvailable,
    required this.moderationStatus,
    this.moderationReason,
    required this.createdAt,
    required this.updatedAt,
  });

  final String id;
  final String sellerId;
  final String? globalProductId;
  final int? acknowledgedGlobalVersion;
  final int? globalCurrentVersion;
  final bool hasNewerGlobalVersion;
  final String sellerCategoryId;
  final String? marketplaceCategoryId;
  final String titleEn;
  final String titleUr;
  final String? descriptionEn;
  final String? descriptionUr;
  final String? imagePath;
  final double pricePkr;
  final String unitType;
  final String? customUnitLabel;
  final String? normalizedBaseUnit;
  final double? normalizedUnitPricePkr;
  final String stockMode;
  final double? stockQty;
  final bool sellerIsAvailable;
  final bool effectiveIsAvailable;
  final String moderationStatus;
  final String? moderationReason;
  final DateTime createdAt;
  final DateTime updatedAt;

  bool get isNumerical => stockMode == 'NUMERICAL';
  bool get isToggle => stockMode == 'TOGGLE';

  String localizedTitle(String languageCode) =>
      languageCode == 'ur' && titleUr.isNotEmpty ? titleUr : titleEn;

  String get unitDisplay =>
      customUnitLabel != null && customUnitLabel!.isNotEmpty
          ? customUnitLabel!
          : unitType;

  factory SellerListing.fromJson(Map<String, dynamic> json) {
    return SellerListing(
      id: (json['id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      globalProductId: json['global_product_id'] as String?,
      acknowledgedGlobalVersion: json['acknowledged_global_version'] != null
          ? parseIntSafe(json['acknowledged_global_version'])
          : null,
      globalCurrentVersion: json['global_current_version'] != null
          ? parseIntSafe(json['global_current_version'])
          : null,
      hasNewerGlobalVersion: (json['has_newer_global_version'] as bool?) ?? false,
      sellerCategoryId: (json['seller_category_id'] as String?) ?? '',
      marketplaceCategoryId: json['marketplace_category_id'] as String?,
      titleEn: (json['title_en'] as String?) ?? '',
      titleUr: (json['title_ur'] as String?) ?? '',
      descriptionEn: json['description_en'] as String?,
      descriptionUr: json['description_ur'] as String?,
      imagePath: json['image_path'] as String?,
      pricePkr: parseDouble(json['price_pkr']),
      unitType: (json['unit_type'] as String?) ?? 'kg',
      customUnitLabel: json['custom_unit_label'] as String?,
      normalizedBaseUnit: json['normalized_base_unit'] as String?,
      normalizedUnitPricePkr:
          parseDoubleOrNull(json['normalized_unit_price_pkr']),
      stockMode: (json['stock_mode'] as String?) ?? 'TOGGLE',
      stockQty: parseDoubleOrNull(json['stock_qty']),
      sellerIsAvailable: (json['seller_is_available'] as bool?) ?? true,
      effectiveIsAvailable: (json['effective_is_available'] as bool?) ?? true,
      moderationStatus: (json['moderation_status'] as String?) ?? 'APPROVED',
      moderationReason: json['moderation_reason'] as String?,
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'seller_id': sellerId,
        'global_product_id': globalProductId,
        'acknowledged_global_version': acknowledgedGlobalVersion,
        'global_current_version': globalCurrentVersion,
        'has_newer_global_version': hasNewerGlobalVersion,
        'seller_category_id': sellerCategoryId,
        'marketplace_category_id': marketplaceCategoryId,
        'title_en': titleEn,
        'title_ur': titleUr,
        'description_en': descriptionEn,
        'description_ur': descriptionUr,
        'image_path': imagePath,
        'price_pkr': pricePkr,
        'unit_type': unitType,
        'custom_unit_label': customUnitLabel,
        'normalized_base_unit': normalizedBaseUnit,
        'normalized_unit_price_pkr': normalizedUnitPricePkr,
        'stock_mode': stockMode,
        'stock_qty': stockQty,
        'seller_is_available': sellerIsAvailable,
        'effective_is_available': effectiveIsAvailable,
        'moderation_status': moderationStatus,
        'moderation_reason': moderationReason,
        'created_at': createdAt.toUtc().toIso8601String(),
        'updated_at': updatedAt.toUtc().toIso8601String(),
      };
}

class SellerListingWarning {
  const SellerListingWarning({
    required this.code,
    required this.message,
    required this.existingListingId,
    required this.existingTitleEn,
    required this.existingTitleUr,
  });

  final String code;
  final String message;
  final String existingListingId;
  final String existingTitleEn;
  final String existingTitleUr;

  factory SellerListingWarning.fromJson(Map<String, dynamic> json) {
    return SellerListingWarning(
      code: (json['code'] as String?) ?? '',
      message: (json['message'] as String?) ?? '',
      existingListingId: (json['existing_listing_id'] as String?) ?? '',
      existingTitleEn: (json['existing_title_en'] as String?) ?? '',
      existingTitleUr: (json['existing_title_ur'] as String?) ?? '',
    );
  }
}

class SellerListingCreateResult {
  const SellerListingCreateResult({
    required this.listing,
    required this.warnings,
  });

  final SellerListing listing;
  final List<SellerListingWarning> warnings;

  factory SellerListingCreateResult.fromJson(Map<String, dynamic> json) {
    final rawWarnings = (json['warnings'] as List<dynamic>?) ?? const [];
    return SellerListingCreateResult(
      listing: SellerListing.fromJson(
        (json['listing'] as Map<String, dynamic>?) ?? const {},
      ),
      warnings: rawWarnings
          .whereType<Map<String, dynamic>>()
          .map(SellerListingWarning.fromJson)
          .toList(),
    );
  }
}

class SellerOrderSummary {
  const SellerOrderSummary({
    required this.id,
    required this.orderNumber,
    required this.customerId,
    this.customerName,
    required this.orderStatus,
    required this.paymentStatus,
    required this.deliveryStatus,
    required this.fulfilmentType,
    required this.scheduleType,
    this.scheduledSlotStart,
    this.scheduledSlotEnd,
    required this.itemsSubtotalPkr,
    required this.deliveryFeePkr,
    required this.platformFeePkr,
    required this.totalCodDuePkr,
    required this.itemCount,
    required this.complaintOpen,
    this.contactPhone,
    required this.phoneMasked,
    required this.createdAt,
    required this.updatedAt,
  });

  final String id;
  final String orderNumber;
  final String customerId;
  final String? customerName;
  final String orderStatus;
  final String paymentStatus;
  final String deliveryStatus;
  final String fulfilmentType;
  final String scheduleType;
  final DateTime? scheduledSlotStart;
  final DateTime? scheduledSlotEnd;
  final double itemsSubtotalPkr;
  final double deliveryFeePkr;
  final double platformFeePkr;
  final double totalCodDuePkr;
  final int itemCount;
  final bool complaintOpen;
  final String? contactPhone;
  final bool phoneMasked;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory SellerOrderSummary.fromJson(Map<String, dynamic> json) {
    return SellerOrderSummary(
      id: (json['id'] as String?) ?? '',
      orderNumber: (json['order_number'] as String?) ?? '',
      customerId: (json['customer_id'] as String?) ?? '',
      customerName: json['customer_name'] as String?,
      orderStatus: (json['order_status'] as String?) ?? '',
      paymentStatus: (json['payment_status'] as String?) ?? '',
      deliveryStatus: (json['delivery_status'] as String?) ?? '',
      fulfilmentType: (json['fulfilment_type'] as String?) ?? 'DELIVERY',
      scheduleType: (json['schedule_type'] as String?) ?? 'IMMEDIATE',
      scheduledSlotStart: parseDateTimeOrNull(json['scheduled_slot_start']),
      scheduledSlotEnd: parseDateTimeOrNull(json['scheduled_slot_end']),
      itemsSubtotalPkr: parseDouble(json['items_subtotal_pkr']),
      deliveryFeePkr: parseDouble(json['delivery_fee_pkr']),
      platformFeePkr: parseDouble(json['platform_fee_pkr']),
      totalCodDuePkr: parseDouble(json['total_cod_due_pkr']),
      itemCount: parseIntSafe(json['item_count']),
      complaintOpen: (json['complaint_open'] as bool?) ?? false,
      contactPhone: json['contact_phone'] as String?,
      phoneMasked: (json['phone_masked'] as bool?) ?? false,
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'order_number': orderNumber,
        'customer_id': customerId,
        'customer_name': customerName,
        'order_status': orderStatus,
        'payment_status': paymentStatus,
        'delivery_status': deliveryStatus,
        'fulfilment_type': fulfilmentType,
        'schedule_type': scheduleType,
        'scheduled_slot_start': scheduledSlotStart?.toUtc().toIso8601String(),
        'scheduled_slot_end': scheduledSlotEnd?.toUtc().toIso8601String(),
        'items_subtotal_pkr': itemsSubtotalPkr,
        'delivery_fee_pkr': deliveryFeePkr,
        'platform_fee_pkr': platformFeePkr,
        'total_cod_due_pkr': totalCodDuePkr,
        'item_count': itemCount,
        'complaint_open': complaintOpen,
        'contact_phone': contactPhone,
        'phone_masked': phoneMasked,
        'created_at': createdAt.toUtc().toIso8601String(),
        'updated_at': updatedAt.toUtc().toIso8601String(),
      };
}

class StockMovementSummary {
  const StockMovementSummary({
    required this.id,
    required this.listingId,
    required this.orderItemSnapshotId,
    required this.movementType,
    this.operationId,
    required this.quantityDelta,
    this.reversedMovementId,
    required this.createdAt,
  });

  final String id;
  final String listingId;
  final String orderItemSnapshotId;
  final String movementType;
  final String? operationId;
  final double quantityDelta;
  final String? reversedMovementId;
  final DateTime createdAt;

  factory StockMovementSummary.fromJson(Map<String, dynamic> json) {
    return StockMovementSummary(
      id: (json['id'] as String?) ?? '',
      listingId: (json['listing_id'] as String?) ?? '',
      orderItemSnapshotId: (json['order_item_snapshot_id'] as String?) ?? '',
      movementType: (json['movement_type'] as String?) ?? '',
      operationId: json['operation_id'] as String?,
      quantityDelta: parseDouble(json['quantity_delta']),
      reversedMovementId: json['reversed_movement_id'] as String?,
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class SellerOrderDetail {
  const SellerOrderDetail({
    required this.id,
    required this.orderNumber,
    required this.customerId,
    this.customerName,
    this.buyerTrust = const CodTrustSummary(),
    required this.sellerId,
    required this.cityId,
    required this.orderStatus,
    required this.paymentStatus,
    required this.deliveryStatus,
    required this.fulfilmentType,
    required this.scheduleType,
    this.scheduledSlotStart,
    this.scheduledSlotEnd,
    this.promisedEtaAt,
    this.revisedEtaAt,
    required this.unavailablePref,
    this.unavailableOriginState,
    this.contactPhone,
    required this.phoneMasked,
    this.deliveryAreaId,
    this.deliveryAddressSnapshot,
    this.pickupCode,
    required this.itemsSubtotalPkr,
    required this.deliveryFeePkr,
    required this.platformFeePkr,
    required this.commissionRateBps,
    required this.commissionAmountPkr,
    required this.totalCodDuePkr,
    this.collectedCashPkr,
    required this.complaintOpen,
    this.stockReservedAt,
    this.stockRestoredAt,
    this.acceptedAt,
    this.preparingStartedAt,
    this.prepCancelUsed = false,
    this.prepCancelOriginState,
    this.prepCancelRequestedAt,
    this.readyForPickupAt,
    this.dispatchedAt,
    this.handedOverAt,
    this.issueWindowEndsAt,
    this.completedAt,
    this.cancelledAt,
    this.cancellationActor,
    this.cancellationReasonCode,
    this.cancellationNote,
    this.failedHandoverAt,
    this.failedHandoverReason,
    this.failedHandoverEvidenceNote,
    this.failedHandoverImagePath,
    this.failedHandoverImageSignedUrl,
    this.failedHandoverAdminStatus,
    this.codDiscrepancy,
    required this.createdAt,
    required this.updatedAt,
    required this.items,
    required this.stockMovements,
    required this.statusHistory,
    required this.activeProposals,
  });

  final String id;
  final String orderNumber;
  final String customerId;
  final String? customerName;
  final CodTrustSummary buyerTrust;
  final String sellerId;
  final String cityId;
  final String orderStatus;
  final String paymentStatus;
  final String deliveryStatus;
  final String fulfilmentType;
  final String scheduleType;
  final DateTime? scheduledSlotStart;
  final DateTime? scheduledSlotEnd;
  final DateTime? promisedEtaAt;
  final DateTime? revisedEtaAt;
  final String unavailablePref;
  final String? unavailableOriginState;
  final String? contactPhone;
  final bool phoneMasked;
  final String? deliveryAreaId;
  final Map<String, dynamic>? deliveryAddressSnapshot;
  final String? pickupCode;
  final double itemsSubtotalPkr;
  final double deliveryFeePkr;
  final double platformFeePkr;
  final int commissionRateBps;
  final double commissionAmountPkr;
  final double totalCodDuePkr;
  final double? collectedCashPkr;
  final bool complaintOpen;
  final DateTime? stockReservedAt;
  final DateTime? stockRestoredAt;
  final DateTime? acceptedAt;
  final DateTime? preparingStartedAt;
  final bool prepCancelUsed;
  final String? prepCancelOriginState;
  final DateTime? prepCancelRequestedAt;
  final DateTime? readyForPickupAt;
  final DateTime? dispatchedAt;
  final DateTime? handedOverAt;
  final DateTime? issueWindowEndsAt;
  final DateTime? completedAt;
  final DateTime? cancelledAt;
  final String? cancellationActor;
  final String? cancellationReasonCode;
  final String? cancellationNote;
  final DateTime? failedHandoverAt;
  final String? failedHandoverReason;
  final String? failedHandoverEvidenceNote;
  final String? failedHandoverImagePath;
  final String? failedHandoverImageSignedUrl;
  final String? failedHandoverAdminStatus;
  final CodDiscrepancySummary? codDiscrepancy;
  final DateTime createdAt;
  final DateTime updatedAt;
  final List<OrderItemSnapshot> items;
  final List<StockMovementSummary> stockMovements;
  final List<OrderStatusHistoryEntry> statusHistory;
  final List<OrderChangeProposal> activeProposals;

  bool get isDelivery => fulfilmentType == 'DELIVERY';
  bool get isPickup => fulfilmentType == 'PICKUP';

  factory SellerOrderDetail.fromJson(Map<String, dynamic> json) {
    final rawItems = (json['items'] as List<dynamic>?) ?? const [];
    final rawMovements = (json['stock_movements'] as List<dynamic>?) ?? const [];
    final rawHistory = (json['status_history'] as List<dynamic>?) ?? const [];
    final rawProposals =
        (json['active_proposals'] as List<dynamic>?) ?? const [];
    final discrepancyMap = json['cod_discrepancy'] as Map<String, dynamic>?;

    return SellerOrderDetail(
      id: (json['id'] as String?) ?? '',
      orderNumber: (json['order_number'] as String?) ?? '',
      customerId: (json['customer_id'] as String?) ?? '',
      customerName: json['customer_name'] as String?,
      buyerTrust: CodTrustSummary.fromJson(
        json['buyer_trust'] as Map<String, dynamic>?,
      ),
      sellerId: (json['seller_id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      orderStatus: (json['order_status'] as String?) ?? '',
      paymentStatus: (json['payment_status'] as String?) ?? '',
      deliveryStatus: (json['delivery_status'] as String?) ?? '',
      fulfilmentType: (json['fulfilment_type'] as String?) ?? 'DELIVERY',
      scheduleType: (json['schedule_type'] as String?) ?? 'IMMEDIATE',
      scheduledSlotStart: parseDateTimeOrNull(json['scheduled_slot_start']),
      scheduledSlotEnd: parseDateTimeOrNull(json['scheduled_slot_end']),
      promisedEtaAt: parseDateTimeOrNull(json['promised_eta_at']),
      revisedEtaAt: parseDateTimeOrNull(json['revised_eta_at']),
      unavailablePref:
          (json['unavailable_pref'] as String?) ?? 'ASK_ME_FIRST',
      unavailableOriginState: json['unavailable_origin_state'] as String?,
      contactPhone: json['contact_phone'] as String?,
      phoneMasked: (json['phone_masked'] as bool?) ?? false,
      deliveryAreaId: json['delivery_area_id'] as String?,
      deliveryAddressSnapshot:
          json['delivery_address_snapshot'] as Map<String, dynamic>?,
      pickupCode: json['pickup_code'] as String?,
      itemsSubtotalPkr: parseDouble(json['items_subtotal_pkr']),
      deliveryFeePkr: parseDouble(json['delivery_fee_pkr']),
      platformFeePkr: parseDouble(json['platform_fee_pkr']),
      commissionRateBps: parseIntSafe(json['commission_rate_bps']),
      commissionAmountPkr: parseDouble(json['commission_amount_pkr']),
      totalCodDuePkr: parseDouble(json['total_cod_due_pkr']),
      collectedCashPkr: parseDoubleOrNull(json['collected_cash_pkr']),
      complaintOpen: (json['complaint_open'] as bool?) ?? false,
      stockReservedAt: parseDateTimeOrNull(json['stock_reserved_at']),
      stockRestoredAt: parseDateTimeOrNull(json['stock_restored_at']),
      acceptedAt: parseDateTimeOrNull(json['accepted_at']),
      preparingStartedAt: parseDateTimeOrNull(json['preparing_started_at']),
      prepCancelUsed: (json['prep_cancel_used'] as bool?) ?? false,
      prepCancelOriginState: json['prep_cancel_origin_state'] as String?,
      prepCancelRequestedAt:
          parseDateTimeOrNull(json['prep_cancel_requested_at']),
      readyForPickupAt: parseDateTimeOrNull(json['ready_for_pickup_at']),
      dispatchedAt: parseDateTimeOrNull(json['dispatched_at']),
      handedOverAt: parseDateTimeOrNull(json['handed_over_at']),
      issueWindowEndsAt: parseDateTimeOrNull(json['issue_window_ends_at']),
      completedAt: parseDateTimeOrNull(json['completed_at']),
      cancelledAt: parseDateTimeOrNull(json['cancelled_at']),
      cancellationActor: json['cancellation_actor'] as String?,
      cancellationReasonCode: json['cancellation_reason_code'] as String?,
      cancellationNote: json['cancellation_note'] as String?,
      failedHandoverAt: parseDateTimeOrNull(json['failed_handover_at']),
      failedHandoverReason: json['failed_handover_reason'] as String?,
      failedHandoverEvidenceNote:
          json['failed_handover_evidence_note'] as String?,
      failedHandoverImagePath: json['failed_handover_image_path'] as String?,
      failedHandoverImageSignedUrl:
          json['failed_handover_image_signed_url'] as String?,
      failedHandoverAdminStatus:
          json['failed_handover_admin_status'] as String?,
      codDiscrepancy: discrepancyMap != null
          ? CodDiscrepancySummary.fromJson(discrepancyMap)
          : null,
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
      items: rawItems
          .whereType<Map<String, dynamic>>()
          .map(OrderItemSnapshot.fromJson)
          .toList(),
      stockMovements: rawMovements
          .whereType<Map<String, dynamic>>()
          .map(StockMovementSummary.fromJson)
          .toList(),
      statusHistory: rawHistory
          .whereType<Map<String, dynamic>>()
          .map(OrderStatusHistoryEntry.fromJson)
          .toList(),
      activeProposals: rawProposals
          .whereType<Map<String, dynamic>>()
          .map(OrderChangeProposal.fromJson)
          .toList(),
    );
  }
}
