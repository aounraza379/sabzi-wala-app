import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/address.dart';
import '../models/auth_me.dart';
import '../models/cart.dart';
import '../models/discovery.dart';
import '../models/order.dart';
import 'api_error.dart';

typedef TokenProvider = Future<String?> Function();

/// Typed HTTP client for Sabzi Wala FastAPI endpoints.
class ApiClient {
  ApiClient({
    required String baseUrl,
    required this._tokenProvider,
    http.Client? httpClient,
  })  : _baseUrl = baseUrl.endsWith('/')
            ? baseUrl.substring(0, baseUrl.length - 1)
            : baseUrl,
        _httpClient = httpClient ?? http.Client();

  final String _baseUrl;
  final TokenProvider _tokenProvider;
  final http.Client _httpClient;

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
}
