import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/address.dart';
import '../models/auth_me.dart';
import '../models/cart.dart';
import '../models/discovery.dart';
import '../models/dispute.dart';
import '../models/notification.dart';
import '../models/order.dart';
import '../models/seller.dart';
import 'api_error.dart';

typedef TokenProvider = Future<String?> Function();
typedef SignedUrlUploader = Future<void> Function(
  String uploadUrl,
  List<int> bytes,
  String mimeType,
);

/// Typed HTTP client for Sabzi Wala FastAPI endpoints.
class ApiClient {
  ApiClient({
    required String baseUrl,
    required this._tokenProvider,
    http.Client? httpClient,
    this._signedUrlUploader,
  })  : _baseUrl = baseUrl.endsWith('/')
            ? baseUrl.substring(0, baseUrl.length - 1)
            : baseUrl,
        _httpClient = httpClient ?? http.Client();

  final String _baseUrl;
  final TokenProvider _tokenProvider;
  final http.Client _httpClient;
  final SignedUrlUploader? _signedUrlUploader;

  Future<Map<String, String>> _buildHeaders({
    bool hasBody = false,
    String? idempotencyKey,
  }) async {
    final headers = <String, String>{
      'Accept': 'application/json',
    };
    if (hasBody) {
      headers['Content-Type'] = 'application/json';
    }
    if (idempotencyKey != null && idempotencyKey.isNotEmpty) {
      headers['Idempotency-Key'] = idempotencyKey;
    }
    final token = await _tokenProvider();
    if (token != null && token.isNotEmpty) {
      headers['Authorization'] = 'Bearer $token';
    }
    return headers;
  }

  Uri _uri(String path, [Map<String, String>? queryParameters]) {
    final parsed = Uri.parse('$_baseUrl$path');
    if (queryParameters == null || queryParameters.isEmpty) {
      return parsed;
    }
    return parsed.replace(queryParameters: queryParameters);
  }

  Map<String, dynamic> _decodeJsonObject(http.Response response) {
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiError.fromResponse(response.statusCode, response.body);
    }
    if (response.body.trim().isEmpty) {
      return const <String, dynamic>{};
    }
    final decoded = jsonDecode(response.body);
    if (decoded is Map<String, dynamic>) {
      return decoded;
    }
    return const <String, dynamic>{};
  }

  /// `GET /api/v1/auth/me?session_login=true|false`
  Future<AuthMe> getAuthMe({bool sessionLogin = false}) async {
    final headers = await _buildHeaders();
    final uri = _uri('/api/v1/auth/me', {
      'session_login': sessionLogin ? 'true' : 'false',
    });
    final response = await _httpClient.get(uri, headers: headers);
    final json = _decodeJsonObject(response);
    return AuthMe.fromJson(json);
  }

  /// `PATCH /api/v1/account/profile`
  Future<Map<String, dynamic>> updateProfile({
    String? fullName,
    String? contactPhone,
    String? preferredLanguage,
  }) async {
    final payload = <String, dynamic>{};
    if (fullName != null) {
      payload['full_name'] = fullName;
    }
    if (contactPhone != null) {
      payload['contact_phone'] = contactPhone;
    }
    if (preferredLanguage != null) {
      payload['preferred_language'] = preferredLanguage;
    }

    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.patch(
      _uri('/api/v1/account/profile'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return _decodeJsonObject(response);
  }

  /// `POST /api/v1/account/security-events/password-changed`
  Future<void> recordPasswordChanged() async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/account/security-events/password-changed'),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    _decodeJsonObject(response);
  }

  // ---------------------------------------------------------------------------
  // Geography & Discovery (Public / Guest + Customer)
  // ---------------------------------------------------------------------------

  /// `GET /api/v1/cities`
  Future<List<City>> getCities() async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(_uri('/api/v1/cities'), headers: headers);
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw.whereType<Map<String, dynamic>>().map(City.fromJson).toList();
  }

  /// `GET /api/v1/cities/{city_id}/areas`
  Future<List<Area>> getCityAreas(String cityId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/cities/$cityId/areas'),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw.whereType<Map<String, dynamic>>().map(Area.fromJson).toList();
  }

  /// `POST /api/v1/locations/snap`
  Future<SnappedLocation> snapLocation({
    required double lat,
    required double lng,
    String? cityId,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'lat': lat,
      'lng': lng,
      if (cityId != null && cityId.isNotEmpty) 'city_id': cityId,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/locations/snap'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SnappedLocation.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/discovery/shops`
  Future<List<ShopSummary>> getDiscoveryShops({
    required String cityId,
    required String fulfilmentType,
    String? areaId,
    required double lat,
    required double lng,
    bool cityWide = false,
    String? categoryId,
    int limit = 20,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final query = <String, String>{
      'city_id': cityId,
      'fulfilment_type': fulfilmentType,
      'lat': lat.toString(),
      'lng': lng.toString(),
      'city_wide': cityWide ? 'true' : 'false',
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (areaId != null && areaId.isNotEmpty) 'area_id': areaId,
      if (categoryId != null && categoryId.isNotEmpty) 'category_id': categoryId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/discovery/shops', query),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(ShopSummary.fromJson)
        .toList();
  }

  /// `GET /api/v1/discovery/search`
  Future<DiscoverySearchResult> searchDiscovery({
    required String query,
    required String cityId,
    required String fulfilmentType,
    String? areaId,
    required double lat,
    required double lng,
    bool cityWide = false,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'q': query,
      'city_id': cityId,
      'fulfilment_type': fulfilmentType,
      'lat': lat.toString(),
      'lng': lng.toString(),
      'city_wide': cityWide ? 'true' : 'false',
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (areaId != null && areaId.isNotEmpty) 'area_id': areaId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/discovery/search', params),
      headers: headers,
    );
    return DiscoverySearchResult.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/discovery/shops/{seller_id}`
  Future<ShopDetail> getShopDetail(
    String sellerId, {
    double? lat,
    double? lng,
    String? areaId,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      if (lat != null) 'lat': lat.toString(),
      if (lng != null) 'lng': lng.toString(),
      if (areaId != null && areaId.isNotEmpty) 'area_id': areaId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/discovery/shops/$sellerId', params),
      headers: headers,
    );
    return ShopDetail.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/discovery/shops/{seller_id}/listings`
  Future<List<ListingItem>> getShopListings(
    String sellerId, {
    String? sellerCategoryId,
    String? marketplaceCategoryId,
    bool availableOnly = false,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'available_only': availableOnly ? 'true' : 'false',
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (sellerCategoryId != null && sellerCategoryId.isNotEmpty)
        'seller_category_id': sellerCategoryId,
      if (marketplaceCategoryId != null && marketplaceCategoryId.isNotEmpty)
        'marketplace_category_id': marketplaceCategoryId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/discovery/shops/$sellerId/listings', params),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(ListingItem.fromJson)
        .toList();
  }

  /// `GET /api/v1/discovery/shops/{seller_id}/reviews`
  Future<ShopReviewsPage> getShopReviews(
    String sellerId, {
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/discovery/shops/$sellerId/reviews', {
        'limit': limit.toString(),
        'offset': offset.toString(),
      }),
      headers: headers,
    );
    return ShopReviewsPage.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/discovery/global-products/{global_product_id}/compare`
  Future<PriceComparePage> compareGlobalProduct(
    String globalProductId, {
    required String cityId,
    required String fulfilmentType,
    String? areaId,
    required double lat,
    required double lng,
    bool cityWide = false,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'city_id': cityId,
      'fulfilment_type': fulfilmentType,
      'lat': lat.toString(),
      'lng': lng.toString(),
      'city_wide': cityWide ? 'true' : 'false',
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (areaId != null && areaId.isNotEmpty) 'area_id': areaId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/discovery/global-products/$globalProductId/compare', params),
      headers: headers,
    );
    return PriceComparePage.fromJson(_decodeJsonObject(response));
  }

  // ---------------------------------------------------------------------------
  // Cart (Authenticated Customer)
  // ---------------------------------------------------------------------------

  /// `GET /api/v1/cart`
  Future<Cart> getCart({String? addressId}) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      if (addressId != null && addressId.isNotEmpty) 'address_id': addressId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/cart', params),
      headers: headers,
    );
    return Cart.fromJson(_decodeJsonObject(response));
  }

  /// `PUT /api/v1/cart/items`
  Future<Cart> upsertCartItem({
    required String listingId,
    required double quantity,
    bool confirmSellerSwitch = false,
    String? fulfilmentType,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'listing_id': listingId,
      'quantity': quantity.toStringAsFixed(3),
      'confirm_seller_switch': confirmSellerSwitch,
      'fulfilment_type': ?fulfilmentType,
    };
    final response = await _httpClient.put(
      _uri('/api/v1/cart/items'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return Cart.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/cart/items/{listing_id}`
  Future<Cart> removeCartItem(String listingId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/cart/items/$listingId'),
      headers: headers,
    );
    return Cart.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/cart`
  Future<Cart> clearCart() async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/cart'),
      headers: headers,
    );
    return Cart.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/cart/merge`
  Future<CartMergeResponse> mergeCart({
    required List<Map<String, dynamic>> items,
    bool confirmSellerSwitch = false,
    String? fulfilmentType,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'items': items,
      'confirm_seller_switch': confirmSellerSwitch,
      'fulfilment_type': ?fulfilmentType,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/cart/merge'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return CartMergeResponse.fromJson(_decodeJsonObject(response));
  }

  // ---------------------------------------------------------------------------
  // Addresses & Orders (Authenticated Customer)
  // ---------------------------------------------------------------------------

  /// `GET /api/v1/account/addresses`
  Future<List<SavedAddress>> getAddresses() async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/account/addresses'),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(SavedAddress.fromJson)
        .toList();
  }

  /// `POST /api/v1/account/addresses`
  Future<SavedAddress> createAddress({
    required String cityId,
    required String areaId,
    required String label,
    required String streetAddress,
    String? landmark,
    required double lat,
    required double lng,
    bool isDefault = false,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'city_id': cityId,
      'area_id': areaId,
      'label': label,
      'street_address': streetAddress,
      if (landmark != null && landmark.isNotEmpty) 'landmark': landmark,
      'lat': lat,
      'lng': lng,
      'is_default': isDefault,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/account/addresses'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SavedAddress.fromJson(_decodeJsonObject(response));
  }

  /// `PATCH /api/v1/account/addresses/{address_id}`
  Future<SavedAddress> updateAddress(
    String addressId, {
    String? cityId,
    String? areaId,
    String? label,
    String? streetAddress,
    String? landmark,
    double? lat,
    double? lng,
    bool? isDefault,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'city_id': ?cityId,
      'area_id': ?areaId,
      'label': ?label,
      'street_address': ?streetAddress,
      'landmark': ?landmark,
      'lat': ?lat,
      'lng': ?lng,
      'is_default': ?isDefault,
    };
    final response = await _httpClient.patch(
      _uri('/api/v1/account/addresses/$addressId'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SavedAddress.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/account/addresses/{address_id}`
  Future<void> deleteAddress(String addressId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/account/addresses/$addressId'),
      headers: headers,
    );
    _decodeJsonObject(response);
  }

  /// `POST /api/v1/orders`
  Future<OrderDetail> createOrder({
    required String sellerId,
    required String fulfilmentType,
    String scheduleType = 'IMMEDIATE',
    String? deliveryAddressId,
    required String contactPhone,
    String unavailablePref = 'ASK_ME_FIRST',
    required List<Map<String, dynamic>> items,
    required String idempotencyKey,
  }) async {
    final headers = await _buildHeaders(
      hasBody: true,
      idempotencyKey: idempotencyKey,
    );
    final payload = <String, dynamic>{
      'seller_id': sellerId,
      'fulfilment_type': fulfilmentType,
      'schedule_type': scheduleType,
      if (deliveryAddressId != null && deliveryAddressId.isNotEmpty)
        'delivery_address_id': deliveryAddressId,
      'contact_phone': contactPhone,
      'unavailable_pref': unavailablePref,
      'items': items,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return OrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/orders`
  Future<List<OrderSummary>> getOrders({
    String? statusGroup,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (statusGroup != null && statusGroup.isNotEmpty)
        'status_group': statusGroup,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/orders', params),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(OrderSummary.fromJson)
        .toList();
  }

  /// `GET /api/v1/orders/{order_id}`
  Future<OrderDetail> getOrderDetail(String orderId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/orders/$orderId'),
      headers: headers,
    );
    return OrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/cancel`
  Future<OrderDetail> cancelOrder(String orderId, {String? note}) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      if (note != null && note.trim().isNotEmpty) 'note': note.trim(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/cancel'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return OrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/unavailable-proposal/respond`
  Future<OrderDetail> respondUnavailableProposal(
    String orderId, {
    required String decision,
    String? note,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'decision': decision,
      if (note != null && note.trim().isNotEmpty) 'note': note.trim(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/unavailable-proposal/respond'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return OrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/confirm-received`
  Future<OrderDetail> confirmOrderReceived(String orderId) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/confirm-received'),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    return OrderDetail.fromJson(_decodeJsonObject(response));
  }

  // ---------------------------------------------------------------------------
  // Seller Onboarding & Verification
  // ---------------------------------------------------------------------------

  /// `POST /api/v1/seller/onboarding/upload-url`
  Future<VerificationUploadUrl> requestOnboardingUploadUrl({
    required String docType,
    required String mimeType,
    required int fileSizeBytes,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/onboarding/upload-url'),
      headers: headers,
      body: jsonEncode({
        'doc_type': docType,
        'mime_type': mimeType,
        'file_size_bytes': fileSizeBytes,
      }),
    );
    return VerificationUploadUrl.fromJson(_decodeJsonObject(response));
  }

  /// Uploads raw bytes to a Supabase Storage signed URL (`PUT`).
  Future<void> uploadToSignedUrl(
    String uploadUrl,
    List<int> bytes,
    String mimeType,
  ) async {
    if (_signedUrlUploader != null) {
      await _signedUrlUploader(uploadUrl, bytes, mimeType);
      return;
    }
    final response = await _httpClient.put(
      Uri.parse(uploadUrl),
      headers: {'Content-Type': mimeType},
      body: bytes,
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiError.fromResponse(response.statusCode, response.body);
    }
  }

  /// `POST /api/v1/seller/onboarding`
  Future<Map<String, dynamic>> submitSellerOnboarding({
    required String cityId,
    required String areaId,
    required String shopNameEn,
    required String shopNameUr,
    required String ownerFullName,
    required String contactPhone,
    required String shopAddress,
    required double lat,
    required double lng,
    required bool pickupEnabled,
    required bool deliveryEnabled,
    double? maxDeliveryRadiusKm,
    double defaultDeliveryFeePkr = 0,
    double? minOrderAmountPkr,
    required List<VerificationDocumentInput> documents,
    String? requestReason,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'city_id': cityId,
      'area_id': areaId,
      'shop_name_en': shopNameEn,
      'shop_name_ur': shopNameUr,
      'owner_full_name': ownerFullName,
      'contact_phone': contactPhone,
      'shop_address': shopAddress,
      'lat': lat,
      'lng': lng,
      'pickup_enabled': pickupEnabled,
      'delivery_enabled': deliveryEnabled,
      if (maxDeliveryRadiusKm != null)
        'max_delivery_radius_km': maxDeliveryRadiusKm.toStringAsFixed(2),
      'default_delivery_fee_pkr': defaultDeliveryFeePkr.toStringAsFixed(2),
      if (minOrderAmountPkr != null)
        'min_order_amount_pkr': minOrderAmountPkr.toStringAsFixed(2),
      'documents': documents.map((d) => d.toJson()).toList(),
      if (requestReason != null && requestReason.trim().isNotEmpty)
        'request_reason': requestReason.trim(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/seller/onboarding'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return _decodeJsonObject(response);
  }

  /// `POST /api/v1/seller/verification/additional`
  Future<Map<String, dynamic>> submitAdditionalVerification({
    required List<VerificationDocumentInput> documents,
    String? requestReason,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'documents': documents.map((d) => d.toJson()).toList(),
      if (requestReason != null && requestReason.trim().isNotEmpty)
        'request_reason': requestReason.trim(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/seller/verification/additional'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return _decodeJsonObject(response);
  }

  // ---------------------------------------------------------------------------
  // Seller Setup & Profile
  // ---------------------------------------------------------------------------

  /// `POST /api/v1/seller/profile/image-upload-url`
  Future<VerificationUploadUrl> requestShopImageUploadUrl({
    required String mimeType,
    required int fileSizeBytes,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/profile/image-upload-url'),
      headers: headers,
      body: jsonEncode({
        'mime_type': mimeType,
        'file_size_bytes': fileSizeBytes,
      }),
    );
    return VerificationUploadUrl.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/seller/profile`
  Future<SellerProfile> getSellerProfile() async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/seller/profile'),
      headers: headers,
    );
    return SellerProfile.fromJson(_decodeJsonObject(response));
  }

  /// `PATCH /api/v1/seller/profile`
  Future<Map<String, dynamic>> patchSellerProfile({
    String? shopNameEn,
    String? shopNameUr,
    String? contactPhone,
    bool? pickupEnabled,
    bool? deliveryEnabled,
    double? defaultDeliveryFeePkr,
    double? maxDeliveryRadiusKm,
    double? minOrderAmountPkr,
    String? shopImagePath,
    bool clearShopImage = false,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'shop_name_en': ?shopNameEn,
      'shop_name_ur': ?shopNameUr,
      'contact_phone': ?contactPhone,
      'pickup_enabled': ?pickupEnabled,
      'delivery_enabled': ?deliveryEnabled,
      if (defaultDeliveryFeePkr != null)
        'default_delivery_fee_pkr': defaultDeliveryFeePkr.toStringAsFixed(2),
      if (maxDeliveryRadiusKm != null)
        'max_delivery_radius_km': maxDeliveryRadiusKm.toStringAsFixed(2),
      if (minOrderAmountPkr != null)
        'min_order_amount_pkr': minOrderAmountPkr.toStringAsFixed(2),
      if (clearShopImage)
        'shop_image_path': null
      else
        'shop_image_path': ?shopImagePath,
    };
    final response = await _httpClient.patch(
      _uri('/api/v1/seller/profile'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return _decodeJsonObject(response);
  }

  /// `PATCH /api/v1/seller/availability`
  Future<SellerAvailabilityState> patchSellerAvailability({
    bool? isManuallyOpen,
    DateTime? tempClosedUntil,
    bool clearTempClosedUntil = false,
    String? tempCloseReason,
    String? vacationStartDate,
    String? vacationEndDate,
    bool clearVacation = false,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'is_manually_open': ?isManuallyOpen,
      if (clearTempClosedUntil)
        'temp_closed_until': null
      else if (tempClosedUntil != null)
        'temp_closed_until': tempClosedUntil.toUtc().toIso8601String(),
      'temp_close_reason': ?tempCloseReason,
      if (clearVacation) ...{
        'vacation_start_date': null,
        'vacation_end_date': null,
      } else ...{
        'vacation_start_date': ?vacationStartDate,
        'vacation_end_date': ?vacationEndDate,
      },
    };
    final response = await _httpClient.patch(
      _uri('/api/v1/seller/availability'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SellerAvailabilityState.fromJson(_decodeJsonObject(response));
  }

  /// `PUT /api/v1/seller/opening-hours`
  Future<List<SellerOpeningHour>> putSellerOpeningHours(
    List<SellerOpeningHour> slots,
  ) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.put(
      _uri('/api/v1/seller/opening-hours'),
      headers: headers,
      body: jsonEncode({
        'slots': slots.map((s) => s.toSlotJson()).toList(),
      }),
    );
    final json = _decodeJsonObject(response);
    final raw = (json['slots'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(SellerOpeningHour.fromJson)
        .toList();
  }

  /// `PUT /api/v1/seller/service-areas`
  Future<List<SellerServiceArea>> putSellerServiceAreas(
    List<SellerServiceArea> areas,
  ) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.put(
      _uri('/api/v1/seller/service-areas'),
      headers: headers,
      body: jsonEncode({
        'areas': areas.map((a) => a.toInputJson()).toList(),
      }),
    );
    final json = _decodeJsonObject(response);
    final raw = (json['areas'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(SellerServiceArea.fromJson)
        .toList();
  }

  // ---------------------------------------------------------------------------
  // Seller Catalogue & Stock
  // ---------------------------------------------------------------------------

  /// `GET /api/v1/seller/categories`
  Future<List<SellerCategory>> getSellerCategories() async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/seller/categories'),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(SellerCategory.fromJson)
        .toList();
  }

  /// `POST /api/v1/seller/categories`
  Future<SellerCategory> createSellerCategory({
    required String nameEn,
    required String nameUr,
    int displayOrder = 0,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/categories'),
      headers: headers,
      body: jsonEncode({
        'name_en': nameEn,
        'name_ur': nameUr,
        'display_order': displayOrder,
      }),
    );
    return SellerCategory.fromJson(_decodeJsonObject(response));
  }

  /// `PATCH /api/v1/seller/categories/{category_id}`
  Future<SellerCategory> patchSellerCategory(
    String categoryId, {
    String? nameEn,
    String? nameUr,
    int? displayOrder,
    bool? isActive,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'name_en': ?nameEn,
      'name_ur': ?nameUr,
      'display_order': ?displayOrder,
      'is_active': ?isActive,
    };
    final response = await _httpClient.patch(
      _uri('/api/v1/seller/categories/$categoryId'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SellerCategory.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/seller/categories/{category_id}`
  Future<void> deleteSellerCategory(String categoryId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/seller/categories/$categoryId'),
      headers: headers,
    );
    _decodeJsonObject(response);
  }

  /// `GET /api/v1/seller/global-products`
  Future<List<GlobalProduct>> getGlobalProducts({
    String? query,
    String? marketplaceCategoryId,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (query != null && query.trim().isNotEmpty) 'q': query.trim(),
      if (marketplaceCategoryId != null && marketplaceCategoryId.isNotEmpty)
        'marketplace_category_id': marketplaceCategoryId,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/seller/global-products', params),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(GlobalProduct.fromJson)
        .toList();
  }

  /// `GET /api/v1/seller/global-products` (all pages via `limit=30` & `has_more`)
  Future<List<GlobalProduct>> getAllGlobalProducts({
    String? query,
    String? marketplaceCategoryId,
  }) async {
    final headers = await _buildHeaders();
    final collected = <GlobalProduct>[];
    var offset = 0;
    const pageLimit = 30;
    const maxPages = 20;

    for (var page = 0; page < maxPages; page++) {
      final params = <String, String>{
        'limit': pageLimit.toString(),
        'offset': offset.toString(),
        if (query != null && query.trim().isNotEmpty) 'q': query.trim(),
        if (marketplaceCategoryId != null && marketplaceCategoryId.isNotEmpty)
          'marketplace_category_id': marketplaceCategoryId,
      };
      final response = await _httpClient.get(
        _uri('/api/v1/seller/global-products', params),
        headers: headers,
      );
      final json = _decodeJsonObject(response);
      final raw = (json['items'] as List<dynamic>?) ?? const [];
      final items = raw
          .whereType<Map<String, dynamic>>()
          .map(GlobalProduct.fromJson)
          .toList();
      collected.addAll(items);
      final hasMore = (json['has_more'] as bool?) ?? false;
      if (!hasMore || items.isEmpty) {
        break;
      }
      offset += pageLimit;
    }
    return collected;
  }

  /// `POST /api/v1/seller/global-product-suggestions`
  Future<Map<String, dynamic>> createGlobalProductSuggestion({
    String? sourceListingId,
    String? suggestedMarketplaceCategoryId,
    required String suggestedNameEn,
    required String suggestedNameUr,
    required String suggestedUnitType,
    String? notes,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      if (sourceListingId != null && sourceListingId.isNotEmpty)
        'source_listing_id': sourceListingId,
      if (suggestedMarketplaceCategoryId != null &&
          suggestedMarketplaceCategoryId.trim().isNotEmpty)
        'suggested_marketplace_category_id':
            suggestedMarketplaceCategoryId.trim(),
      'suggested_name_en': suggestedNameEn,
      'suggested_name_ur': suggestedNameUr,
      'suggested_unit_type': suggestedUnitType,
      if (notes != null && notes.trim().isNotEmpty) 'notes': notes.trim(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/seller/global-product-suggestions'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return _decodeJsonObject(response);
  }

  /// `GET /api/v1/seller/listings`
  Future<List<SellerListing>> getSellerListings({
    String? sellerCategoryId,
    String? stockMode,
    bool availableOnly = false,
    String? query,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'available_only': availableOnly ? 'true' : 'false',
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (sellerCategoryId != null && sellerCategoryId.isNotEmpty)
        'seller_category_id': sellerCategoryId,
      if (stockMode != null && stockMode.isNotEmpty) 'stock_mode': stockMode,
      if (query != null && query.trim().isNotEmpty) 'q': query.trim(),
    };
    final response = await _httpClient.get(
      _uri('/api/v1/seller/listings', params),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(SellerListing.fromJson)
        .toList();
  }

  /// `POST /api/v1/seller/listings`
  Future<SellerListingCreateResult> createSellerListing({
    required String sellerCategoryId,
    String? globalProductId,
    String? marketplaceCategoryId,
    required String titleEn,
    required String titleUr,
    String? descriptionEn,
    String? descriptionUr,
    required double pricePkr,
    required String unitType,
    String? customUnitLabel,
    required String stockMode,
    double? stockQty,
    bool sellerIsAvailable = true,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'seller_category_id': sellerCategoryId,
      if (globalProductId != null && globalProductId.isNotEmpty)
        'global_product_id': globalProductId,
      if (marketplaceCategoryId != null && marketplaceCategoryId.isNotEmpty)
        'marketplace_category_id': marketplaceCategoryId,
      'title_en': titleEn,
      'title_ur': titleUr,
      if (descriptionEn != null && descriptionEn.trim().isNotEmpty)
        'description_en': descriptionEn.trim(),
      if (descriptionUr != null && descriptionUr.trim().isNotEmpty)
        'description_ur': descriptionUr.trim(),
      'price_pkr': pricePkr.toStringAsFixed(2),
      'unit_type': unitType,
      if (customUnitLabel != null && customUnitLabel.trim().isNotEmpty)
        'custom_unit_label': customUnitLabel.trim(),
      'stock_mode': stockMode,
      if (stockMode == 'NUMERICAL' && stockQty != null)
        'stock_qty': stockQty.toStringAsFixed(3),
      'seller_is_available': sellerIsAvailable,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/seller/listings'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SellerListingCreateResult.fromJson(_decodeJsonObject(response));
  }

  /// `PATCH /api/v1/seller/listings/{listing_id}`
  Future<SellerListing> patchSellerListing(
    String listingId, {
    String? sellerCategoryId,
    String? titleEn,
    String? titleUr,
    double? pricePkr,
    String? unitType,
    String? customUnitLabel,
    String? stockMode,
    double? stockQty,
    bool? sellerIsAvailable,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'seller_category_id': ?sellerCategoryId,
      'title_en': ?titleEn,
      'title_ur': ?titleUr,
      if (pricePkr != null) 'price_pkr': pricePkr.toStringAsFixed(2),
      'unit_type': ?unitType,
      'custom_unit_label': ?customUnitLabel,
      'stock_mode': ?stockMode,
      if (stockQty != null) 'stock_qty': stockQty.toStringAsFixed(3),
      'seller_is_available': ?sellerIsAvailable,
    };
    final response = await _httpClient.patch(
      _uri('/api/v1/seller/listings/$listingId'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return SellerListing.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/seller/listings/{listing_id}`
  Future<void> deleteSellerListing(String listingId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/seller/listings/$listingId'),
      headers: headers,
    );
    _decodeJsonObject(response);
  }

  /// `POST /api/v1/seller/listings/{listing_id}/acknowledge-global-version`
  Future<SellerListing> acknowledgeGlobalVersion(
    String listingId, {
    bool applyTitleEn = true,
    bool applyTitleUr = true,
    bool applyDefaultUnit = true,
    bool applyReferenceImage = false,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/listings/$listingId/acknowledge-global-version'),
      headers: headers,
      body: jsonEncode({
        'apply_title_en': applyTitleEn,
        'apply_title_ur': applyTitleUr,
        'apply_default_unit': applyDefaultUnit,
        'apply_reference_image': applyReferenceImage,
      }),
    );
    return SellerListing.fromJson(_decodeJsonObject(response));
  }

  // ---------------------------------------------------------------------------
  // Seller Orders & Fulfilment
  // ---------------------------------------------------------------------------

  /// `GET /api/v1/seller/orders?tab=...`
  Future<List<SellerOrderSummary>> getSellerOrders({
    SellerOrderTab? tab,
    int limit = 30,
    int offset = 0,
  }) async {
    final headers = await _buildHeaders();
    final params = <String, String>{
      'limit': limit.toString(),
      'offset': offset.toString(),
      if (tab != null) 'tab': tab.apiValue,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/seller/orders', params),
      headers: headers,
    );
    final json = _decodeJsonObject(response);
    final raw = (json['items'] as List<dynamic>?) ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(SellerOrderSummary.fromJson)
        .toList();
  }

  /// `GET /api/v1/seller/orders/{order_id}`
  Future<SellerOrderDetail> getSellerOrderDetail(String orderId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/seller/orders/$orderId'),
      headers: headers,
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/accept`
  Future<SellerOrderDetail> acceptSellerOrder(
    String orderId, {
    int? etaMinutes,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/accept'),
      headers: headers,
      body: jsonEncode({
        'eta_minutes': ?etaMinutes,
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/reject`
  Future<SellerOrderDetail> rejectSellerOrder(
    String orderId, {
    required String reason,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/reject'),
      headers: headers,
      body: jsonEncode({'reason': reason}),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/start-preparing`
  Future<SellerOrderDetail> startPreparingSellerOrder(String orderId) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/start-preparing'),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/ready-for-pickup`
  Future<SellerOrderDetail> readyForPickupSellerOrder(String orderId) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/ready-for-pickup'),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/dispatch`
  Future<SellerOrderDetail> dispatchSellerOrder(
    String orderId, {
    int? revisedEtaMinutes,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/dispatch'),
      headers: headers,
      body: jsonEncode({
        'revised_eta_minutes': ?revisedEtaMinutes,
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/prep-cancel/respond`
  Future<SellerOrderDetail> respondPrepCancelSellerOrder(
    String orderId, {
    required String decision,
    String? note,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/prep-cancel/respond'),
      headers: headers,
      body: jsonEncode({
        'decision': decision,
        if (note != null && note.trim().isNotEmpty) 'note': note.trim(),
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/emergency-cancel`
  Future<SellerOrderDetail> emergencyCancelSellerOrder(
    String orderId, {
    required String reasonCode,
    required String note,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/emergency-cancel'),
      headers: headers,
      body: jsonEncode({
        'reason_code': reasonCode,
        'note': note,
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/unavailable-items`
  Future<SellerOrderDetail> submitUnavailableItems(
    String orderId, {
    required List<Map<String, dynamic>> unavailableItems,
    bool acceptRemainingIfPlaced = false,
    int? etaMinutes,
    String? reasonNote,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/unavailable-items'),
      headers: headers,
      body: jsonEncode({
        'unavailable_items': unavailableItems,
        'accept_remaining_if_placed': acceptRemainingIfPlaced,
        'eta_minutes': ?etaMinutes,
        if (reasonNote != null && reasonNote.trim().isNotEmpty)
          'reason_note': reasonNote.trim(),
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/handover`
  Future<SellerOrderDetail> handoverSellerOrder(
    String orderId, {
    required bool cashReceived,
    required double collectedCashPkr,
    String? discrepancyNote,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/handover'),
      headers: headers,
      body: jsonEncode({
        'cash_received': cashReceived,
        'collected_cash_pkr': collectedCashPkr.toStringAsFixed(2),
        if (discrepancyNote != null && discrepancyNote.trim().isNotEmpty)
          'discrepancy_note': discrepancyNote.trim(),
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/seller/orders/{order_id}/failed-handover`
  Future<SellerOrderDetail> failedHandoverSellerOrder(
    String orderId, {
    required String reason,
    required String note,
    String? evidenceImagePath,
    required bool restoreStock,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/seller/orders/$orderId/failed-handover'),
      headers: headers,
      body: jsonEncode({
        'reason': reason,
        'note': note,
        if (evidenceImagePath != null && evidenceImagePath.trim().isNotEmpty)
          'evidence_image_path': evidenceImagePath.trim(),
        'restore_stock': restoreStock,
      }),
    );
    return SellerOrderDetail.fromJson(_decodeJsonObject(response));
  }

  // ---------------------------------------------------------------------------
  // Disputes, Evidence Files, & Verified Reviews
  // ---------------------------------------------------------------------------

  /// `POST /api/v1/disputes/evidence/upload-url`
  Future<DisputeEvidenceUploadUrl> createDisputeEvidenceUploadUrl({
    required String mimeType,
    required int fileSizeBytes,
    String? orderId,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'mime_type': mimeType,
      'file_size_bytes': fileSizeBytes,
      if (orderId != null && orderId.isNotEmpty) 'order_id': orderId,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/disputes/evidence/upload-url'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return DisputeEvidenceUploadUrl.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/complaints`
  Future<OrderComplaint> createOrderComplaint(
    String orderId, {
    required String complaintType,
    required String description,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'complaint_type': complaintType,
      'description': description,
      'evidence_files': evidenceFiles.map((e) => e.toJson()).toList(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/complaints'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return OrderComplaint.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/cod-discrepancy`
  Future<CodDiscrepancy> createCodDiscrepancy(
    String orderId, {
    required double claimedCashPkr,
    required String description,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'claimed_cash_pkr': claimedCashPkr.toStringAsFixed(2),
      'description': description,
      'evidence_files': evidenceFiles.map((e) => e.toJson()).toList(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/cod-discrepancy'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return CodDiscrepancy.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/cod-discrepancy/customer-note`
  Future<CodDiscrepancy> addCodDiscrepancyCustomerNote(
    String orderId, {
    required String note,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'note': note,
      'evidence_files': evidenceFiles.map((e) => e.toJson()).toList(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/cod-discrepancy/customer-note'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return CodDiscrepancy.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/complaints/{complaint_id}/seller-response`
  Future<OrderComplaint> submitComplaintSellerResponse(
    String complaintId, {
    required String sellerResponse,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'seller_response': sellerResponse,
      'evidence_files': evidenceFiles.map((e) => e.toJson()).toList(),
    };
    final response = await _httpClient.post(
      _uri('/api/v1/complaints/$complaintId/seller-response'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return OrderComplaint.fromJson(_decodeJsonObject(response));
  }

  /// `GET /api/v1/disputes/evidence/{evidence_id}/signed-url`
  Future<DisputeEvidenceSignedUrl> getDisputeEvidenceSignedUrl(
    String evidenceId,
  ) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.get(
      _uri('/api/v1/disputes/evidence/$evidenceId/signed-url'),
      headers: headers,
    );
    return DisputeEvidenceSignedUrl.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/disputes/evidence/{evidence_id}`
  Future<DisputeEvidenceDeleteResult> deleteDisputeEvidence(
    String evidenceId,
  ) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/disputes/evidence/$evidenceId'),
      headers: headers,
    );
    return DisputeEvidenceDeleteResult.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/orders/{order_id}/review`
  Future<VerifiedReview> createOrderReview(
    String orderId, {
    required int rating,
    String? commentText,
    List<String> imagePaths = const [],
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final payload = <String, dynamic>{
      'rating': rating,
      if (commentText != null && commentText.trim().isNotEmpty)
        'comment_text': commentText.trim(),
      'image_paths': imagePaths,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/orders/$orderId/review'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return VerifiedReview.fromJson(_decodeJsonObject(response));
  }

  // ---------------------------------------------------------------------------
  // Notifications & Device Tokens (FCM)
  // ---------------------------------------------------------------------------

  /// `GET /api/v1/notifications?target_role=&limit=&offset=`
  Future<NotificationListPage> getNotifications({
    String? targetRole,
    int limit = 30,
    int offset = 0,
  }) async {
    final clampedLimit = limit.clamp(1, 30);
    final safeOffset = offset < 0 ? 0 : offset;
    final headers = await _buildHeaders();
    final params = <String, String>{
      'limit': clampedLimit.toString(),
      'offset': safeOffset.toString(),
      if (targetRole != null && targetRole.isNotEmpty)
        'target_role': targetRole,
    };
    final response = await _httpClient.get(
      _uri('/api/v1/notifications', params),
      headers: headers,
    );
    return NotificationListPage.fromJson(_decodeJsonObject(response));
  }

  /// `PATCH /api/v1/notifications/{notification_id}/read`
  Future<NotificationReadResult> markNotificationRead(
    String notificationId,
  ) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.patch(
      _uri('/api/v1/notifications/$notificationId/read'),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    return NotificationReadResult.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/notifications/read-all?target_role=`
  Future<NotificationReadAllResult> markAllNotificationsRead({
    String? targetRole,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final params = <String, String>{
      if (targetRole != null && targetRole.isNotEmpty)
        'target_role': targetRole,
    };
    final response = await _httpClient.post(
      _uri('/api/v1/notifications/read-all', params),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    return NotificationReadAllResult.fromJson(_decodeJsonObject(response));
  }

  /// `POST /api/v1/account/device-tokens`
  Future<DeviceToken> upsertDeviceToken({
    required String fcmToken,
    required String platform,
  }) async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/account/device-tokens'),
      headers: headers,
      body: jsonEncode({
        'fcm_token': fcmToken,
        'platform': platform,
      }),
    );
    return DeviceToken.fromJson(_decodeJsonObject(response));
  }

  /// `DELETE /api/v1/account/device-tokens/{token_id}`
  Future<DeviceTokenDeleteResult> deleteDeviceToken(String tokenId) async {
    final headers = await _buildHeaders();
    final response = await _httpClient.delete(
      _uri('/api/v1/account/device-tokens/$tokenId'),
      headers: headers,
    );
    return DeviceTokenDeleteResult.fromJson(_decodeJsonObject(response));
  }
}
