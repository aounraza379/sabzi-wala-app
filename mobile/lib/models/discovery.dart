import 'json_helpers.dart';

class City {
  const City({
    required this.id,
    required this.slug,
    required this.nameEn,
    required this.nameUr,
    required this.timezone,
    required this.centerLat,
    required this.centerLng,
  });

  final String id;
  final String slug;
  final String nameEn;
  final String nameUr;
  final String timezone;
  final double centerLat;
  final double centerLng;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && nameUr.isNotEmpty ? nameUr : nameEn;

  factory City.fromJson(Map<String, dynamic> json) {
    return City(
      id: (json['id'] as String?) ?? '',
      slug: (json['slug'] as String?) ?? '',
      nameEn: (json['name_en'] as String?) ?? '',
      nameUr: (json['name_ur'] as String?) ?? '',
      timezone: (json['timezone'] as String?) ?? 'Asia/Karachi',
      centerLat: parseDouble(json['center_lat']),
      centerLng: parseDouble(json['center_lng']),
    );
  }

  Map<String, dynamic> toJson() {
    return <String, dynamic>{
      'id': id,
      'slug': slug,
      'name_en': nameEn,
      'name_ur': nameUr,
      'timezone': timezone,
      'center_lat': centerLat,
      'center_lng': centerLng,
    };
  }
}

class Area {
  const Area({
    required this.id,
    required this.cityId,
    required this.nameEn,
    required this.nameUr,
    required this.centroidLat,
    required this.centroidLng,
    this.distanceKm,
  });

  final String id;
  final String cityId;
  final String nameEn;
  final String nameUr;
  final double centroidLat;
  final double centroidLng;
  final double? distanceKm;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && nameUr.isNotEmpty ? nameUr : nameEn;

  factory Area.fromJson(Map<String, dynamic> json) {
    return Area(
      id: (json['id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      nameEn: (json['name_en'] as String?) ?? '',
      nameUr: (json['name_ur'] as String?) ?? '',
      centroidLat: parseDouble(json['centroid_lat']),
      centroidLng: parseDouble(json['centroid_lng']),
      distanceKm: parseDoubleOrNull(json['distance_km']),
    );
  }

  Map<String, dynamic> toJson() {
    return <String, dynamic>{
      'id': id,
      'city_id': cityId,
      'name_en': nameEn,
      'name_ur': nameUr,
      'centroid_lat': centroidLat,
      'centroid_lng': centroidLng,
      if (distanceKm != null) 'distance_km': distanceKm,
    };
  }
}

class SnappedLocation {
  const SnappedLocation({
    required this.snapped,
    required this.thresholdKm,
    this.area,
    this.nearestArea,
  });

  final bool snapped;
  final double thresholdKm;
  final Area? area;
  final Area? nearestArea;

  factory SnappedLocation.fromJson(Map<String, dynamic> json) {
    final areaRaw = json['area'];
    final nearestRaw = json['nearest_area'];
    return SnappedLocation(
      snapped: (json['snapped'] as bool?) ?? false,
      thresholdKm: parseDouble(json['threshold_km'], 15.0),
      area: areaRaw is Map<String, dynamic> ? Area.fromJson(areaRaw) : null,
      nearestArea: nearestRaw is Map<String, dynamic>
          ? Area.fromJson(nearestRaw)
          : null,
    );
  }
}

class ShopSummary {
  const ShopSummary({
    required this.sellerId,
    required this.cityId,
    required this.areaId,
    required this.shopNameEn,
    required this.shopNameUr,
    this.shopAddress,
    this.shopImageUrl,
    required this.lat,
    required this.lng,
    required this.distanceKm,
    required this.isCurrentlyOpen,
    this.closedReasonBadge,
    required this.pickupEnabled,
    required this.deliveryEnabled,
    required this.deliveryFeePkr,
    this.minOrderAmountPkr,
    required this.ratingCount,
    this.avgRating,
  });

  final String sellerId;
  final String cityId;
  final String areaId;
  final String shopNameEn;
  final String shopNameUr;
  final String? shopAddress;
  final String? shopImageUrl;
  final double lat;
  final double lng;
  final double distanceKm;
  final bool isCurrentlyOpen;
  final String? closedReasonBadge;
  final bool pickupEnabled;
  final bool deliveryEnabled;
  final double deliveryFeePkr;
  final double? minOrderAmountPkr;
  final int ratingCount;
  final double? avgRating;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  factory ShopSummary.fromJson(Map<String, dynamic> json) {
    return ShopSummary(
      sellerId: (json['seller_id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      areaId: (json['area_id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      shopAddress: json['shop_address'] as String?,
      shopImageUrl: json['shop_image_url'] as String?,
      lat: parseDouble(json['lat']),
      lng: parseDouble(json['lng']),
      distanceKm: parseDouble(json['distance_km']),
      isCurrentlyOpen: (json['is_currently_open'] as bool?) ?? false,
      closedReasonBadge: json['closed_reason_badge'] as String?,
      pickupEnabled: (json['pickup_enabled'] as bool?) ?? false,
      deliveryEnabled: (json['delivery_enabled'] as bool?) ?? false,
      deliveryFeePkr: parseDouble(json['delivery_fee_pkr']),
      minOrderAmountPkr: parseDoubleOrNull(json['min_order_amount_pkr']),
      ratingCount: parseIntSafe(json['rating_count']),
      avgRating: parseDoubleOrNull(json['avg_rating']),
    );
  }

  Map<String, dynamic> toJson() {
    return <String, dynamic>{
      'seller_id': sellerId,
      'city_id': cityId,
      'area_id': areaId,
      'shop_name_en': shopNameEn,
      'shop_name_ur': shopNameUr,
      'shop_address': shopAddress,
      'shop_image_url': shopImageUrl,
      'lat': lat,
      'lng': lng,
      'distance_km': distanceKm,
      'is_currently_open': isCurrentlyOpen,
      'closed_reason_badge': closedReasonBadge,
      'pickup_enabled': pickupEnabled,
      'delivery_enabled': deliveryEnabled,
      'delivery_fee_pkr': deliveryFeePkr,
      'min_order_amount_pkr': minOrderAmountPkr,
      'rating_count': ratingCount,
      'avg_rating': avgRating,
    };
  }
}

class OpeningHour {
  const OpeningHour({
    required this.dayOfWeek,
    required this.openTime,
    required this.closeTime,
  });

  final int dayOfWeek;
  final String openTime;
  final String closeTime;

  factory OpeningHour.fromJson(Map<String, dynamic> json) {
    return OpeningHour(
      dayOfWeek: parseIntSafe(json['day_of_week']),
      openTime: (json['open_time'] as String?) ?? '',
      closeTime: (json['close_time'] as String?) ?? '',
    );
  }
}

class ServiceArea {
  const ServiceArea({
    required this.areaId,
    required this.nameEn,
    required this.nameUr,
    this.deliveryFeeOverridePkr,
  });

  final String areaId;
  final String nameEn;
  final String nameUr;
  final double? deliveryFeeOverridePkr;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && nameUr.isNotEmpty ? nameUr : nameEn;

  factory ServiceArea.fromJson(Map<String, dynamic> json) {
    return ServiceArea(
      areaId: (json['area_id'] as String?) ?? '',
      nameEn: (json['name_en'] as String?) ?? '',
      nameUr: (json['name_ur'] as String?) ?? '',
      deliveryFeeOverridePkr:
          parseDoubleOrNull(json['delivery_fee_override_pkr']),
    );
  }
}

class SellerCategoryPublic {
  const SellerCategoryPublic({
    required this.id,
    required this.nameEn,
    required this.nameUr,
    required this.displayOrder,
  });

  final String id;
  final String nameEn;
  final String nameUr;
  final int displayOrder;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && nameUr.isNotEmpty ? nameUr : nameEn;

  factory SellerCategoryPublic.fromJson(Map<String, dynamic> json) {
    return SellerCategoryPublic(
      id: (json['id'] as String?) ?? '',
      nameEn: (json['name_en'] as String?) ?? '',
      nameUr: (json['name_ur'] as String?) ?? '',
      displayOrder: parseIntSafe(json['display_order']),
    );
  }
}

class ShopDetail {
  const ShopDetail({
    required this.sellerId,
    required this.cityId,
    required this.areaId,
    required this.shopNameEn,
    required this.shopNameUr,
    this.shopAddress,
    this.shopImageUrl,
    required this.lat,
    required this.lng,
    this.distanceKm,
    required this.isCurrentlyOpen,
    this.closedReasonBadge,
    required this.pickupEnabled,
    required this.deliveryEnabled,
    this.maxDeliveryRadiusKm,
    required this.defaultDeliveryFeePkr,
    required this.effectiveDeliveryFeePkr,
    this.minOrderAmountPkr,
    required this.ratingCount,
    this.avgRating,
    required this.openingHours,
    required this.serviceAreas,
    required this.sellerCategories,
  });

  final String sellerId;
  final String cityId;
  final String areaId;
  final String shopNameEn;
  final String shopNameUr;
  final String? shopAddress;
  final String? shopImageUrl;
  final double lat;
  final double lng;
  final double? distanceKm;
  final bool isCurrentlyOpen;
  final String? closedReasonBadge;
  final bool pickupEnabled;
  final bool deliveryEnabled;
  final double? maxDeliveryRadiusKm;
  final double defaultDeliveryFeePkr;
  final double effectiveDeliveryFeePkr;
  final double? minOrderAmountPkr;
  final int ratingCount;
  final double? avgRating;
  final List<OpeningHour> openingHours;
  final List<ServiceArea> serviceAreas;
  final List<SellerCategoryPublic> sellerCategories;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  factory ShopDetail.fromJson(Map<String, dynamic> json) {
    final hoursRaw = (json['opening_hours'] as List<dynamic>?) ?? const [];
    final areasRaw = (json['service_areas'] as List<dynamic>?) ?? const [];
    final catsRaw = (json['seller_categories'] as List<dynamic>?) ?? const [];
    return ShopDetail(
      sellerId: (json['seller_id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      areaId: (json['area_id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      shopAddress: json['shop_address'] as String?,
      shopImageUrl: json['shop_image_url'] as String?,
      lat: parseDouble(json['lat']),
      lng: parseDouble(json['lng']),
      distanceKm: parseDoubleOrNull(json['distance_km']),
      isCurrentlyOpen: (json['is_currently_open'] as bool?) ?? false,
      closedReasonBadge: json['closed_reason_badge'] as String?,
      pickupEnabled: (json['pickup_enabled'] as bool?) ?? false,
      deliveryEnabled: (json['delivery_enabled'] as bool?) ?? false,
      maxDeliveryRadiusKm: parseDoubleOrNull(json['max_delivery_radius_km']),
      defaultDeliveryFeePkr: parseDouble(json['default_delivery_fee_pkr']),
      effectiveDeliveryFeePkr: parseDouble(json['effective_delivery_fee_pkr']),
      minOrderAmountPkr: parseDoubleOrNull(json['min_order_amount_pkr']),
      ratingCount: parseIntSafe(json['rating_count']),
      avgRating: parseDoubleOrNull(json['avg_rating']),
      openingHours: hoursRaw
          .whereType<Map<String, dynamic>>()
          .map(OpeningHour.fromJson)
          .toList(),
      serviceAreas: areasRaw
          .whereType<Map<String, dynamic>>()
          .map(ServiceArea.fromJson)
          .toList(),
      sellerCategories: catsRaw
          .whereType<Map<String, dynamic>>()
          .map(SellerCategoryPublic.fromJson)
          .toList(),
    );
  }
}

class ListingItem {
  const ListingItem({
    required this.id,
    required this.sellerId,
    this.globalProductId,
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
    this.shopNameEn,
    this.shopNameUr,
    this.distanceKm,
    this.isCurrentlyOpen,
  });

  final String id;
  final String sellerId;
  final String? globalProductId;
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
  final String? shopNameEn;
  final String? shopNameUr;
  final double? distanceKm;
  final bool? isCurrentlyOpen;

  String localizedTitle(String languageCode) =>
      languageCode == 'ur' && titleUr.isNotEmpty ? titleUr : titleEn;

  String localizedShopName(String languageCode) =>
      languageCode == 'ur' && (shopNameUr ?? '').isNotEmpty
          ? shopNameUr!
          : (shopNameEn ?? '');

  String get unitDisplay =>
      customUnitLabel != null && customUnitLabel!.isNotEmpty
          ? customUnitLabel!
          : unitType;

  factory ListingItem.fromJson(Map<String, dynamic> json) {
    return ListingItem(
      id: (json['id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      globalProductId: json['global_product_id'] as String?,
      sellerCategoryId: (json['seller_category_id'] as String?) ?? '',
      marketplaceCategoryId: json['marketplace_category_id'] as String?,
      titleEn: (json['title_en'] as String?) ?? '',
      titleUr: (json['title_ur'] as String?) ?? '',
      descriptionEn: json['description_en'] as String?,
      descriptionUr: json['description_ur'] as String?,
      imagePath: json['image_path'] as String?,
      pricePkr: parseDouble(json['price_pkr']),
      unitType: (json['unit_type'] as String?) ?? '',
      customUnitLabel: json['custom_unit_label'] as String?,
      normalizedBaseUnit: json['normalized_base_unit'] as String?,
      normalizedUnitPricePkr:
          parseDoubleOrNull(json['normalized_unit_price_pkr']),
      stockMode: (json['stock_mode'] as String?) ?? 'UNLIMITED',
      stockQty: parseDoubleOrNull(json['stock_qty']),
      sellerIsAvailable: (json['seller_is_available'] as bool?) ?? true,
      effectiveIsAvailable: (json['effective_is_available'] as bool?) ?? false,
      shopNameEn: json['shop_name_en'] as String?,
      shopNameUr: json['shop_name_ur'] as String?,
      distanceKm: parseDoubleOrNull(json['distance_km']),
      isCurrentlyOpen: json['is_currently_open'] as bool?,
    );
  }
}

class ShopReview {
  const ShopReview({
    required this.id,
    required this.rating,
    this.commentText,
    required this.imagePaths,
    this.reviewerDisplayName,
    required this.createdAt,
  });

  final String id;
  final int rating;
  final String? commentText;
  final List<String> imagePaths;
  final String? reviewerDisplayName;
  final DateTime createdAt;

  factory ShopReview.fromJson(Map<String, dynamic> json) {
    final imgs = (json['image_paths'] as List<dynamic>?) ?? const [];
    return ShopReview(
      id: (json['id'] as String?) ?? '',
      rating: parseIntSafe(json['rating']),
      commentText: json['comment_text'] as String?,
      imagePaths: imgs.whereType<String>().toList(),
      reviewerDisplayName: json['reviewer_display_name'] as String?,
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class ShopReviewsPage {
  const ShopReviewsPage({
    required this.sellerId,
    required this.ratingCount,
    this.avgRating,
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
    required this.hasMore,
  });

  final String sellerId;
  final int ratingCount;
  final double? avgRating;
  final List<ShopReview> items;
  final int total;
  final int limit;
  final int offset;
  final bool hasMore;

  factory ShopReviewsPage.fromJson(Map<String, dynamic> json) {
    final itemsRaw = (json['items'] as List<dynamic>?) ?? const [];
    return ShopReviewsPage(
      sellerId: (json['seller_id'] as String?) ?? '',
      ratingCount: parseIntSafe(json['rating_count']),
      avgRating: parseDoubleOrNull(json['avg_rating']),
      items: itemsRaw
          .whereType<Map<String, dynamic>>()
          .map(ShopReview.fromJson)
          .toList(),
      total: parseIntSafe(json['total']),
      limit: parseIntSafe(json['limit'], 30),
      offset: parseIntSafe(json['offset']),
      hasMore: (json['has_more'] as bool?) ?? false,
    );
  }
}

class GlobalProductInfo {
  const GlobalProductInfo({
    required this.id,
    required this.marketplaceCategoryId,
    required this.canonicalNameEn,
    required this.canonicalNameUr,
    required this.romanUrduAliases,
    required this.defaultUnitType,
    this.referenceImagePath,
  });

  final String id;
  final String marketplaceCategoryId;
  final String canonicalNameEn;
  final String canonicalNameUr;
  final String romanUrduAliases;
  final String defaultUnitType;
  final String? referenceImagePath;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && canonicalNameUr.isNotEmpty
          ? canonicalNameUr
          : canonicalNameEn;

  factory GlobalProductInfo.fromJson(Map<String, dynamic> json) {
    return GlobalProductInfo(
      id: (json['id'] as String?) ?? '',
      marketplaceCategoryId: (json['marketplace_category_id'] as String?) ?? '',
      canonicalNameEn: (json['canonical_name_en'] as String?) ?? '',
      canonicalNameUr: (json['canonical_name_ur'] as String?) ?? '',
      romanUrduAliases: (json['roman_urdu_aliases'] as String?) ?? '',
      defaultUnitType: (json['default_unit_type'] as String?) ?? '',
      referenceImagePath: json['reference_image_path'] as String?,
    );
  }
}

class PriceCompareItem {
  const PriceCompareItem({
    required this.listingId,
    required this.sellerId,
    required this.shopNameEn,
    required this.shopNameUr,
    required this.titleEn,
    required this.titleUr,
    required this.pricePkr,
    required this.unitType,
    required this.normalizedBaseUnit,
    required this.normalizedUnitPricePkr,
    required this.stockMode,
    this.stockQty,
    required this.distanceKm,
    required this.isCurrentlyOpen,
    required this.deliveryFeePkr,
  });

  final String listingId;
  final String sellerId;
  final String shopNameEn;
  final String shopNameUr;
  final String titleEn;
  final String titleUr;
  final double pricePkr;
  final String unitType;
  final String normalizedBaseUnit;
  final double normalizedUnitPricePkr;
  final String stockMode;
  final double? stockQty;
  final double distanceKm;
  final bool isCurrentlyOpen;
  final double deliveryFeePkr;

  String localizedShopName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  String localizedTitle(String languageCode) =>
      languageCode == 'ur' && titleUr.isNotEmpty ? titleUr : titleEn;

  factory PriceCompareItem.fromJson(Map<String, dynamic> json) {
    return PriceCompareItem(
      listingId: (json['listing_id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      titleEn: (json['title_en'] as String?) ?? '',
      titleUr: (json['title_ur'] as String?) ?? '',
      pricePkr: parseDouble(json['price_pkr']),
      unitType: (json['unit_type'] as String?) ?? '',
      normalizedBaseUnit: (json['normalized_base_unit'] as String?) ?? '',
      normalizedUnitPricePkr: parseDouble(json['normalized_unit_price_pkr']),
      stockMode: (json['stock_mode'] as String?) ?? 'UNLIMITED',
      stockQty: parseDoubleOrNull(json['stock_qty']),
      distanceKm: parseDouble(json['distance_km']),
      isCurrentlyOpen: (json['is_currently_open'] as bool?) ?? false,
      deliveryFeePkr: parseDouble(json['delivery_fee_pkr']),
    );
  }
}

class PriceComparePage {
  const PriceComparePage({
    required this.globalProduct,
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
    required this.hasMore,
  });

  final GlobalProductInfo globalProduct;
  final List<PriceCompareItem> items;
  final int total;
  final int limit;
  final int offset;
  final bool hasMore;

  factory PriceComparePage.fromJson(Map<String, dynamic> json) {
    final gpRaw = json['global_product'];
    final itemsRaw = (json['items'] as List<dynamic>?) ?? const [];
    return PriceComparePage(
      globalProduct: gpRaw is Map<String, dynamic>
          ? GlobalProductInfo.fromJson(gpRaw)
          : const GlobalProductInfo(
              id: '',
              marketplaceCategoryId: '',
              canonicalNameEn: '',
              canonicalNameUr: '',
              romanUrduAliases: '',
              defaultUnitType: '',
            ),
      items: itemsRaw
          .whereType<Map<String, dynamic>>()
          .map(PriceCompareItem.fromJson)
          .toList(),
      total: parseIntSafe(json['total']),
      limit: parseIntSafe(json['limit'], 30),
      offset: parseIntSafe(json['offset']),
      hasMore: (json['has_more'] as bool?) ?? false,
    );
  }
}

class DiscoverySearchResult {
  const DiscoverySearchResult({
    required this.query,
    required this.shops,
    required this.listings,
    required this.totalListings,
    required this.hasMoreListings,
  });

  final String query;
  final List<ShopSummary> shops;
  final List<ListingItem> listings;
  final int totalListings;
  final bool hasMoreListings;

  factory DiscoverySearchResult.fromJson(Map<String, dynamic> json) {
    final shopsRaw = (json['shops'] as List<dynamic>?) ?? const [];
    final listingsNode = json['listings'] as Map<String, dynamic>?;
    final listingsRaw =
        (listingsNode?['items'] as List<dynamic>?) ?? const <dynamic>[];
    return DiscoverySearchResult(
      query: (json['query'] as String?) ?? '',
      shops: shopsRaw
          .whereType<Map<String, dynamic>>()
          .map(ShopSummary.fromJson)
          .toList(),
      listings: listingsRaw
          .whereType<Map<String, dynamic>>()
          .map(ListingItem.fromJson)
          .toList(),
      totalListings: parseIntSafe(listingsNode?['total']),
      hasMoreListings: (listingsNode?['has_more'] as bool?) ?? false,
    );
  }
}
