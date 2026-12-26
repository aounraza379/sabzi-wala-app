import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/services/fcm_service.dart';
import 'package:sabzi_wala/services/secure_storage_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/notification_state.dart';

import 'fakes.dart';

const String _secretEvidencePath = 'orders/order-2/u-1/evidence-secret.jpg';

http.Response _jsonResp(Object data, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(data)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

class _TrackingAuthGateway extends FakeAuthGateway {
  _TrackingAuthGateway({
    super.initialSession,
    required this.eventLog,
  });

  final List<String> eventLog;

  @override
  Future<void> signOut() async {
    eventLog.add('AUTH_SIGN_OUT');
    await super.signOut();
  }
}

class _StatefulOrder {
  _StatefulOrder({
    required this.id,
    required this.orderNumber,
    required this.orderStatus,
    required this.paymentStatus,
    required this.deliveryStatus,
    this.complaintOpen = false,
    this.canReview = false,
    this.issueWindowEndsAt,
  });

  final String id;
  final String orderNumber;
  String orderStatus;
  String paymentStatus;
  String deliveryStatus;
  bool complaintOpen;
  bool canReview;
  String? issueWindowEndsAt;
  final List<Map<String, dynamic>> statusHistory = [];

  Map<String, dynamic> toCustomerSummaryJson() => {
        'id': id,
        'order_number': orderNumber,
        'seller_id': 'seller-1',
        'shop_name_en': 'Fresh Mandi',
        'shop_name_ur': 'فریش منڈی',
        'order_status': orderStatus,
        'payment_status': paymentStatus,
        'delivery_status': deliveryStatus,
        'fulfilment_type': 'DELIVERY',
        'schedule_type': 'IMMEDIATE',
        'items_subtotal_pkr': '150.00',
        'delivery_fee_pkr': '50.00',
        'platform_fee_pkr': '10.00',
        'total_cod_due_pkr': '210.00',
        'item_count': 1,
        'complaint_open': complaintOpen,
        'can_review': canReview,
        'created_at': '2026-12-17T10:00:00Z',
        'updated_at': '2026-12-17T12:00:00Z',
      };

  Map<String, dynamic> toCustomerDetailJson() => {
        'id': id,
        'order_number': orderNumber,
        'customer_id': '11111111-1111-4111-8111-111111111111',
        'seller_id': 'seller-1',
        'city_id': 'city-1',
        'shop_name_en': 'Fresh Mandi',
        'shop_name_ur': 'فریش منڈی',
        'order_status': orderStatus,
        'payment_status': paymentStatus,
        'delivery_status': deliveryStatus,
        'fulfilment_type': 'DELIVERY',
        'schedule_type': 'IMMEDIATE',
        'unavailable_pref': 'ASK_ME_FIRST',
        'contact_phone': '+923001234567',
        'phone_masked': orderStatus == 'PLACED',
        'items_subtotal_pkr': '150.00',
        'delivery_fee_pkr': '50.00',
        'platform_fee_pkr': '10.00',
        'commission_rate_bps': 500,
        'commission_amount_pkr': '7.50',
        'total_cod_due_pkr': '210.00',
        'complaint_open': complaintOpen,
        'can_review': canReview,
        'prep_cancel_used': false,
        'issue_window_ends_at': issueWindowEndsAt,
        'created_at': '2026-12-17T10:00:00Z',
        'updated_at': '2026-12-17T12:00:00Z',
        'items': [
          {
            'id': 'snap-1',
            'listing_id': 'list-1',
            'snapshot_name_en': 'Red Potato',
            'snapshot_name_ur': 'لال آلو',
            'snapshot_unit_type': 'KG',
            'snapshot_unit_price_pkr': '150.00',
            'original_quantity': '1.000',
            'original_line_total_pkr': '150.00',
            'active_quantity': '1.000',
            'active_line_total_pkr': '150.00',
            'line_status': 'ACTIVE',
          },
        ],
        'status_history': statusHistory,
        'active_proposals': const [],
      };

  Map<String, dynamic> toSellerSummaryJson() => {
        'id': id,
        'order_number': orderNumber,
        'customer_id': '11111111-1111-4111-8111-111111111111',
        'customer_name': 'Ali Hassan',
        'order_status': orderStatus,
        'payment_status': paymentStatus,
        'delivery_status': deliveryStatus,
        'fulfilment_type': 'DELIVERY',
        'schedule_type': 'IMMEDIATE',
        'items_subtotal_pkr': '150.00',
        'delivery_fee_pkr': '50.00',
        'platform_fee_pkr': '10.00',
        'total_cod_due_pkr': '210.00',
        'item_count': 1,
        'complaint_open': complaintOpen,
        'phone_masked': false,
        'created_at': '2026-12-17T10:00:00Z',
        'updated_at': '2026-12-17T12:00:00Z',
      };

  Map<String, dynamic> toSellerDetailJson() => {
        'id': id,
        'order_number': orderNumber,
        'customer_id': '11111111-1111-4111-8111-111111111111',
        'customer_name': 'Ali Hassan',
        'seller_id': 'seller-1',
        'city_id': 'city-1',
        'order_status': orderStatus,
        'payment_status': paymentStatus,
        'delivery_status': deliveryStatus,
        'fulfilment_type': 'DELIVERY',
        'schedule_type': 'IMMEDIATE',
        'unavailable_pref': 'ASK_ME_FIRST',
        'phone_masked': false,
        'contact_phone': '+923001234567',
        'items_subtotal_pkr': '150.00',
        'delivery_fee_pkr': '50.00',
        'platform_fee_pkr': '10.00',
        'commission_rate_bps': 500,
        'commission_amount_pkr': '7.50',
        'total_cod_due_pkr': '210.00',
        'complaint_open': complaintOpen,
        'created_at': '2026-12-17T10:00:00Z',
        'updated_at': '2026-12-17T12:00:00Z',
        'items': [
          {
            'id': 'snap-1',
            'listing_id': 'list-1',
            'snapshot_name_en': 'Red Potato',
            'snapshot_name_ur': 'لال آلو',
            'snapshot_unit_type': 'KG',
            'snapshot_unit_price_pkr': '150.00',
            'original_quantity': '1.000',
            'original_line_total_pkr': '150.00',
            'active_quantity': '1.000',
            'active_line_total_pkr': '150.00',
            'line_status': 'ACTIVE',
          },
        ],
        'stock_movements': const [],
        'status_history': statusHistory,
        'active_proposals': const [],
      };
}

class _StatefulE2EBackend {
  _StatefulE2EBackend({
    required this.authMeJson,
    this.eventLog,
    List<_StatefulOrder>? initialOrders,
  }) {
    if (initialOrders != null) {
      for (final o in initialOrders) {
        orders[o.id] = o;
      }
    }
  }

  final Map<String, dynamic> authMeJson;
  final List<String>? eventLog;
  final Map<String, _StatefulOrder> orders = {};
  final List<http.Request> requests = [];
  final List<String> uploadedSignedUrls = [];

  bool hasCartItem = false;
  bool cartMergeCalled = false;
  bool deviceTokenRegistered = false;
  bool deviceTokenDeleted = false;
  String? capturedIdempotencyKey;
  Map<String, dynamic>? capturedCheckoutBody;
  Map<String, dynamic>? capturedHandoverBody;
  Map<String, dynamic>? capturedReviewBody;
  Map<String, dynamic>? capturedProfilePatch;
  bool markAllNotificationsReadCalled = false;
  bool evidenceSignedUrlFetched = false;

  final List<Map<String, dynamic>> notifications = [
    {
      'id': 'notif-1',
      'user_id': '11111111-1111-4111-8111-111111111111',
      'target_role': 'customer',
      'order_id': 'order-1',
      'title_en': 'Order Update',
      'title_ur': 'آرڈر کی اطلاع',
      'body_en': 'Your Fresh Mandi order update is ready.',
      'body_ur': 'آپ کے آرڈر کی تازہ ترین اطلاع۔',
      'deep_link_route': '/orders/order-1',
      'is_read': false,
      'read_at': null,
      'created_at': '2026-12-17T12:00:00Z',
    },
  ];

  Map<String, dynamic> _serverCartJson() => {
        'cart_id': 'cart-1',
        'seller': hasCartItem
            ? {
                'id': 'seller-1',
                'shop_name_en': 'Fresh Mandi',
                'shop_name_ur': 'فریش منڈی',
                'verification_status': 'VERIFIED_ACTIVE',
                'pickup_enabled': true,
                'delivery_enabled': true,
                'default_delivery_fee_pkr': '50.00',
                'min_order_amount_pkr': '100.00',
                'is_currently_open': true,
              }
            : null,
        'fulfilment_type': hasCartItem ? 'DELIVERY' : null,
        'items': hasCartItem
            ? [
                {
                  'listing_id': 'list-1',
                  'title_en': 'Red Potato',
                  'title_ur': 'لال آلو',
                  'unit_type': 'KG',
                  'unit_price_pkr': '150.00',
                  'quantity': '1.000',
                  'line_total_pkr': '150.00',
                  'stock_mode': 'NUMERICAL',
                  'stock_qty': '20.000',
                  'effective_is_available': true,
                  'is_quantity_available': true,
                },
              ]
            : const [],
        'items_subtotal_pkr': hasCartItem ? '150.00' : '0.00',
        'delivery_fee_pkr': hasCartItem ? '50.00' : null,
        'platform_fee_pkr': hasCartItem ? '10.00' : '0.00',
        'estimated_total_pkr': hasCartItem ? '210.00' : '0.00',
        'meets_min_order': true,
        'has_unavailable_items': false,
      };

  Future<http.Response> handle(http.Request req) async {
    requests.add(req);
    final path = req.url.path;

    // Auth & Account
    if (req.method == 'GET' && path == '/api/v1/auth/me') {
      return _jsonResp(authMeJson);
    }
    if (req.method == 'PATCH' && path == '/api/v1/account/profile') {
      capturedProfilePatch = jsonDecode(req.body) as Map<String, dynamic>;
      return _jsonResp({'ok': true});
    }
    if (req.method == 'POST' && path == '/api/v1/account/device-tokens') {
      deviceTokenRegistered = true;
      eventLog?.add('REGISTER_DEVICE_TOKEN');
      return _jsonResp({
        'id': 'dt-1',
        'user_id': '11111111-1111-4111-8111-111111111111',
        'fcm_token': 'fcm-e2e-token-123456',
        'platform': 'android',
        'is_active': true,
        'last_seen_at': '2026-12-17T12:00:00Z',
        'created_at': '2026-12-17T12:00:00Z',
      }, 201);
    }
    if (req.method == 'DELETE' && path == '/api/v1/account/device-tokens/dt-1') {
      deviceTokenDeleted = true;
      eventLog?.add('DELETE_DEVICE_TOKEN');
      return _jsonResp({'id': 'dt-1', 'is_active': false});
    }
    if (req.method == 'GET' && path == '/api/v1/account/addresses') {
      return _jsonResp({
        'items': [
          {
            'id': 'addr-1',
            'user_id': '11111111-1111-4111-8111-111111111111',
            'city_id': 'city-1',
            'area_id': 'area-1',
            'area_name_en': 'D-Ground',
            'label': 'Home',
            'street_address': 'House 12, D-Ground',
            'lat': 31.41,
            'lng': 73.11,
            'is_default': true,
            'created_at': '2026-12-01T10:00:00Z',
          },
        ],
      });
    }

    // Discovery
    if (req.method == 'GET' && path == '/api/v1/cities') {
      return _jsonResp({
        'items': [
          {
            'id': 'city-1',
            'slug': 'faisalabad',
            'name_en': 'Faisalabad',
            'name_ur': 'فیصل آباد',
            'timezone': 'Asia/Karachi',
            'center_lat': 31.4504,
            'center_lng': 73.1350,
          },
        ],
      });
    }
    if (req.method == 'GET' && path == '/api/v1/cities/city-1/areas') {
      return _jsonResp({
        'city_id': 'city-1',
        'items': [
          {
            'id': 'area-1',
            'city_id': 'city-1',
            'name_en': 'D-Ground',
            'name_ur': 'ڈی گراؤنڈ',
            'centroid_lat': 31.41,
            'centroid_lng': 73.11,
          },
        ],
      });
    }
    if (req.method == 'GET' && path == '/api/v1/discovery/shops') {
      return _jsonResp({
        'items': [
          {
            'seller_id': 'seller-1',
            'city_id': 'city-1',
            'area_id': 'area-1',
            'shop_name_en': 'Fresh Mandi',
            'shop_name_ur': 'فریش منڈی',
            'shop_address': 'Block A, D-Ground',
            'lat': 31.41,
            'lng': 73.11,
            'distance_km': 0.8,
            'is_currently_open': true,
            'closed_reason_badge': null,
            'pickup_enabled': true,
            'delivery_enabled': true,
            'delivery_fee_pkr': '50.00',
            'min_order_amount_pkr': '100.00',
            'rating_count': 5,
            'avg_rating': 4.8,
          },
        ],
        'total': 1,
        'limit': 20,
        'offset': 0,
        'has_more': false,
      });
    }
    if (req.method == 'GET' && path == '/api/v1/discovery/shops/seller-1') {
      return _jsonResp({
        'seller_id': 'seller-1',
        'city_id': 'city-1',
        'area_id': 'area-1',
        'shop_name_en': 'Fresh Mandi',
        'shop_name_ur': 'فریش منڈی',
        'shop_address': 'Block A, D-Ground',
        'lat': 31.41,
        'lng': 73.11,
        'distance_km': 0.8,
        'is_currently_open': true,
        'closed_reason_badge': null,
        'pickup_enabled': true,
        'delivery_enabled': true,
        'default_delivery_fee_pkr': '50.00',
        'effective_delivery_fee_pkr': '50.00',
        'min_order_amount_pkr': '100.00',
        'rating_count': 5,
        'avg_rating': 4.8,
        'opening_hours': const [],
        'service_areas': const [],
        'seller_categories': const [],
      });
    }
    if (req.method == 'GET' &&
        path == '/api/v1/discovery/shops/seller-1/listings') {
      return _jsonResp({
        'items': [
          {
            'id': 'list-1',
            'seller_id': 'seller-1',
            'global_product_id': 'gp-1',
            'seller_category_id': 'cat-1',
            'title_en': 'Red Potato',
            'title_ur': 'لال آلو',
            'price_pkr': '150.00',
            'unit_type': 'KG',
            'normalized_base_unit': 'KG',
            'normalized_unit_price_pkr': '150.00',
            'stock_mode': 'NUMERICAL',
            'stock_qty': '20.000',
            'seller_is_available': true,
            'effective_is_available': true,
          },
        ],
        'total': 1,
        'limit': 30,
        'offset': 0,
        'has_more': false,
      });
    }
    if (req.method == 'GET' &&
        path == '/api/v1/discovery/shops/seller-1/reviews') {
      return _jsonResp({
        'seller_id': 'seller-1',
        'rating_count': 0,
        'avg_rating': null,
        'items': const [],
        'total': 0,
        'limit': 30,
        'offset': 0,
        'has_more': false,
      });
    }

    // Cart & Merge
    if (req.method == 'POST' && path == '/api/v1/cart/merge') {
      cartMergeCalled = true;
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      final items = (body['items'] as List<dynamic>?) ?? const [];
      hasCartItem = items.isNotEmpty;
      return _jsonResp({
        'cart': _serverCartJson(),
        'skipped_items': const [],
        'warnings': const [],
      });
    }
    if (req.method == 'GET' && path == '/api/v1/cart') {
      return _jsonResp(_serverCartJson());
    }

    // Customer Checkout & Orders
    if (req.method == 'POST' && path == '/api/v1/orders') {
      capturedIdempotencyKey = req.headers['Idempotency-Key'];
      capturedCheckoutBody = jsonDecode(req.body) as Map<String, dynamic>;
      hasCartItem = false;
      final order = _StatefulOrder(
        id: 'order-1',
        orderNumber: 'SW-2026-0001',
        orderStatus: 'PLACED',
        paymentStatus: 'COD_PENDING',
        deliveryStatus: 'PENDING',
      );
      orders[order.id] = order;
      return _jsonResp(order.toCustomerDetailJson(), 201);
    }
    if (req.method == 'GET' && path == '/api/v1/orders') {
      final list = orders.values.map((o) => o.toCustomerSummaryJson()).toList();
      return _jsonResp({
        'items': list,
        'total': list.length,
        'limit': 30,
        'offset': 0,
        'has_more': false,
      });
    }
    if (req.method == 'GET' && path.startsWith('/api/v1/orders/')) {
      final id = path.split('/').last;
      final order = orders[id];
      if (order != null) {
        return _jsonResp(order.toCustomerDetailJson());
      }
    }
    if (req.method == 'POST' && path.endsWith('/confirm-received')) {
      final id = path.split('/')[4];
      final order = orders[id]!;
      order.orderStatus = 'COMPLETED';
      order.canReview = true;
      return _jsonResp(order.toCustomerDetailJson());
    }
    if (req.method == 'POST' && path.endsWith('/review')) {
      final id = path.split('/')[4];
      final order = orders[id]!;
      capturedReviewBody = jsonDecode(req.body) as Map<String, dynamic>;
      order.canReview = false;
      return _jsonResp({
        'id': 'rev-1',
        'order_id': order.id,
        'customer_id': '11111111-1111-4111-8111-111111111111',
        'seller_id': 'seller-1',
        'rating': capturedReviewBody!['rating'] ?? 5,
        'comment_text': capturedReviewBody!['comment_text'],
        'image_paths': const [],
        'moderation_status': 'VISIBLE',
        'created_at': '2026-12-17T12:20:00Z',
      }, 201);
    }

    // Seller Orders & Fulfilment
    if (req.method == 'GET' && path == '/api/v1/seller/orders') {
      final list = orders.values.map((o) => o.toSellerSummaryJson()).toList();
      return _jsonResp({
        'items': list,
        'total': list.length,
        'limit': 30,
        'offset': 0,
        'has_more': false,
      });
    }
    if (req.method == 'GET' && path.startsWith('/api/v1/seller/orders/')) {
      final id = path.split('/').last;
      final order = orders[id];
      if (order != null) {
        return _jsonResp(order.toSellerDetailJson());
      }
    }
    if (req.method == 'POST' && path.startsWith('/api/v1/seller/orders/')) {
      final parts = path.split('/');
      final id = parts[5];
      final action = parts[6];
      final order = orders[id]!;
      if (action == 'accept') {
        order.orderStatus = 'ACCEPTED';
      } else if (action == 'start-preparing') {
        order.orderStatus = 'PREPARING';
      } else if (action == 'dispatch') {
        order.orderStatus = 'OUT_FOR_DELIVERY';
        order.deliveryStatus = 'OUT_FOR_DELIVERY';
      } else if (action == 'handover') {
        capturedHandoverBody = jsonDecode(req.body) as Map<String, dynamic>;
        order.orderStatus = 'DELIVERED_PENDING_CONFIRM';
        order.paymentStatus = 'COD_COLLECTED';
        order.deliveryStatus = 'HANDED_OVER';
      }
      return _jsonResp(order.toSellerDetailJson());
    }

    // Disputes & Evidence
    if (req.method == 'POST' &&
        path == '/api/v1/disputes/evidence/upload-url') {
      return _jsonResp({
        'bucket': 'dispute-evidence',
        'storage_path': _secretEvidencePath,
        'upload_url': 'https://storage.sabziwala.test/put/ev-2',
        'expires_in_seconds': 300,
      });
    }
    if (req.method == 'POST' && path.endsWith('/complaints')) {
      final id = path.split('/')[4];
      final order = orders[id]!;
      order.complaintOpen = true;
      return _jsonResp({
        'id': 'comp-2',
        'order_id': order.id,
        'customer_id': '11111111-1111-4111-8111-111111111111',
        'seller_id': 'seller-1',
        'complaint_type': 'SPOILED_ITEM',
        'description': 'Bruised tomatoes arrived',
        'status': 'OPEN',
        'created_at': '2026-12-17T12:10:00Z',
        'updated_at': '2026-12-17T12:10:00Z',
        'evidence_files': [
          {
            'id': 'ev-2',
            'complaint_id': 'comp-2',
            'uploaded_by': '11111111-1111-4111-8111-111111111111',
            'storage_path': _secretEvidencePath,
            'mime_type': 'image/jpeg',
            'file_size_bytes': 2048,
            'created_at': '2026-12-17T12:10:00Z',
          },
        ],
      }, 201);
    }
    if (req.method == 'GET' &&
        path == '/api/v1/disputes/evidence/ev-2/signed-url') {
      evidenceSignedUrlFetched = true;
      return _jsonResp({
        'evidence_id': 'ev-2',
        'bucket': 'dispute-evidence',
        'storage_path': _secretEvidencePath,
        'signed_url': 'https://storage.sabziwala.test/signed/ev-2',
        'expires_in_seconds': 300,
      });
    }

    // Notifications
    if (req.method == 'GET' && path == '/api/v1/notifications') {
      final unread =
          notifications.where((n) => n['is_read'] == false).toList().length;
      return _jsonResp({
        'items': notifications,
        'total': notifications.length,
        'limit': 30,
        'offset': 0,
        'has_more': false,
        'unread_count': unread,
      });
    }
    if (req.method == 'POST' && path == '/api/v1/notifications/read-all') {
      markAllNotificationsReadCalled = true;
      var count = 0;
      for (final n in notifications) {
        if (n['is_read'] == false) {
          n['is_read'] = true;
          n['read_at'] = '2026-12-17T12:30:00Z';
          count += 1;
        }
      }
      return _jsonResp({
        'marked_count': count,
        'target_role': 'customer',
        'read_at': '2026-12-17T12:30:00Z',
      });
    }

    return _jsonResp({'ok': true});
  }
}

({
  AppState appState,
  NotificationState notificationState,
  _TrackingAuthGateway gateway,
}) _buildAppDependencies({
  required _StatefulE2EBackend backend,
  AuthSessionInfo? initialSession,
  List<String>? eventLog,
}) {
  final storage = InMemorySecureStorageService();
  final gateway = _TrackingAuthGateway(
    initialSession: initialSession,
    eventLog: eventLog ?? <String>[],
  );
  final apiClient = ApiClient(
    baseUrl: 'https://api.sabziwala.test',
    httpClient: MockClient(backend.handle),
    signedUrlUploader: (uploadUrl, bytes, mimeType) async {
      backend.uploadedSignedUrls.add(uploadUrl);
    },
    tokenProvider: () async =>
        gateway.currentSession?.accessToken ?? await storage.readAccessToken(),
  );
  final authService = AuthService(
    gateway: gateway,
    storage: storage,
    apiClient: apiClient,
  );
  final appState = AppState(
    authService: authService,
    storage: storage,
    apiClient: apiClient,
  );
  final notificationState = NotificationState(
    apiClient: apiClient,
    fcmService: FcmService(
      tokenProvider: () async => 'fcm-e2e-token-123456',
      platform: 'android',
    ),
    isAuthenticated: initialSession != null,
  );
  return (
    appState: appState,
    notificationState: notificationState,
    gateway: gateway,
  );
}

Future<void> _tapScrollable(WidgetTester tester, Finder finder) async {
  await tester.scrollUntilVisible(
    finder,
    200,
    scrollable: find.byType(Scrollable).first,
  );
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  group('Milestone M20 — Full E2E Lifecycle Journeys', () {
    testWidgets(
      'Journey 1: Guest discovery -> cart merge + FCM register -> COD checkout -> Seller accept/prepare/dispatch/handover -> Customer confirm + review -> Notifications read-all',
      (tester) async {
        final backend = _StatefulE2EBackend(
          authMeJson: buildAuthMeJson(
            roles: const ['customer', 'seller'],
            sellerStatus: 'VERIFIED_ACTIVE',
            sellerId: 'seller-1',
          ),
        );
        final deps = _buildAppDependencies(backend: backend);
        await tester.pumpWidget(
          SabziWalaApp(
            appState: deps.appState,
            notificationState: deps.notificationState,
          ),
        );
        await deps.appState.bootstrap();
        await tester.pumpAndSettle();

        // 1. Guest discovery -> open shop -> add to guest cart
        await tester.tap(find.byKey(const Key('continue_as_guest_button')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('shop_card_seller-1')), findsOneWidget);

        await tester.tap(find.byKey(const Key('shop_card_seller-1')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('add_to_cart_list-1')));
        await tester.pumpAndSettle();

        await tester.pageBack();
        await tester.pump(const Duration(seconds: 5));
        await tester.pumpAndSettle();

        // 2. Cart -> Sign in -> verifies cart/merge + device-tokens
        await tester.tap(find.byKey(const Key('nav_cart')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('cart_sign_in_button')));
        await tester.pumpAndSettle();

        await tester.enterText(
          find.byKey(const Key('email_field')),
          'ali@example.com',
        );
        await tester.enterText(
          find.byKey(const Key('password_field')),
          'SecretPass123!',
        );
        await tester.tap(find.byKey(const Key('auth_submit_button')));
        await tester.pumpAndSettle();

        expect(backend.cartMergeCalled, isTrue);
        expect(backend.deviceTokenRegistered, isTrue);
        // Seller account defaults to Seller Mode on sign-in; switch to Customer Mode for checkout
        expect(deps.appState.mode, AppMode.seller);
        await tester.tap(find.byTooltip('Open navigation menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('drawer_customer_mode')));
        await tester.pumpAndSettle();

        // 3. Open Cart -> Proceed to Checkout -> COD IMMEDIATE with Idempotency-Key
        await tester.tap(find.byKey(const Key('nav_cart')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('proceed_to_checkout_button')));
        await tester.pumpAndSettle();

        await _tapScrollable(tester, find.byKey(const Key('place_order_button')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('cod_confirm_dialog')), findsOneWidget);
        await tester.tap(find.byKey(const Key('cod_confirm_submit_button')));
        await tester.pump(const Duration(seconds: 5));
        await tester.pumpAndSettle();

        expect(backend.capturedIdempotencyKey, isNotNull);
        expect(backend.capturedIdempotencyKey!.length, greaterThanOrEqualTo(32));
        expect(backend.capturedCheckoutBody?['schedule_type'], 'IMMEDIATE');
        expect(find.text('SW-2026-0001'), findsOneWidget);

        // 4. Back to HomeShell -> Drawer switch to Seller Mode
        await tester.pageBack();
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('Open navigation menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('drawer_seller_mode')));
        await tester.pumpAndSettle();

        // 5. Seller opens order -> accept -> start preparing -> dispatch -> single-screen handover + COD
        await tester.tap(find.byKey(const Key('seller_order_card_order-1')));
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('order_accept_btn')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('accept_confirm_btn')));
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('order_start_preparing_btn')));
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('order_dispatch_btn')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('dispatch_confirm_btn')));
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('handover_cod_card')), findsOneWidget);
        expect(
          find.byKey(const Key('handover_cash_received_switch')),
          findsOneWidget,
        );
        await _tapScrollable(
          tester,
          find.byKey(const Key('handover_complete_btn')),
        );
        expect(backend.capturedHandoverBody?['cash_received'], isTrue);
        expect(
          backend.orders['order-1']?.orderStatus,
          'DELIVERED_PENDING_CONFIRM',
        );

        // 6. Back -> Switch to Customer Mode -> Orders -> Confirm Received -> Verified Review
        await tester.pageBack();
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('Open navigation menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('drawer_customer_mode')));
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('nav_orders')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('order_card_order-1')));
        await tester.pumpAndSettle();

        await _tapScrollable(
          tester,
          find.byKey(const Key('confirm_received_button')),
        );
        expect(backend.orders['order-1']?.orderStatus, 'COMPLETED');
        await tester.scrollUntilVisible(
          find.byKey(const Key('verified_review_card')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('verified_review_card')), findsOneWidget);

        await tester.scrollUntilVisible(
          find.byKey(const Key('submit_review_button')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        await tester.enterText(
          find.byKey(const Key('review_comment_field')),
          'Super fresh potatoes!',
        );
        await tester.tap(find.byKey(const Key('submit_review_button')));
        await tester.pumpAndSettle();

        expect(backend.capturedReviewBody?['rating'], 5);
        expect(
          backend.capturedReviewBody?['comment_text'],
          'Super fresh potatoes!',
        );
        expect(find.byKey(const Key('review_submitted_card')), findsOneWidget);

        // 7. Back -> Notifications feed + mark all read
        await tester.pageBack();
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('home_notifications_button')),
          findsOneWidget,
        );
        await tester.tap(find.byKey(const Key('home_notifications_button')));
        await tester.pumpAndSettle();

        expect(find.text('Order Update'), findsOneWidget);
        await tester.tap(find.byKey(const Key('notifications_mark_all_read_btn')));
        await tester.pumpAndSettle();

        expect(backend.markAllNotificationsReadCalled, isTrue);
        expect(deps.notificationState.unreadCount, 0);
      },
    );

    testWidgets(
      'Journey 2: 2h issue window complaint + evidence signed URL (no raw storage_path) + review blocked + UR RTL + Sign-Out token deactivation ordering',
      (tester) async {
        final eventLog = <String>[];
        final order2 = _StatefulOrder(
          id: 'order-2',
          orderNumber: 'SW-2026-0002',
          orderStatus: 'COMPLETED',
          paymentStatus: 'COD_COLLECTED',
          deliveryStatus: 'HANDED_OVER',
          complaintOpen: false,
          canReview: true,
          issueWindowEndsAt: DateTime.now()
              .toUtc()
              .add(const Duration(hours: 2))
              .toIso8601String(),
        );
        final backend = _StatefulE2EBackend(
          authMeJson: buildAuthMeJson(
            roles: const ['customer'],
          ),
          eventLog: eventLog,
          initialOrders: [order2],
        );
        final deps = _buildAppDependencies(
          backend: backend,
          initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
          eventLog: eventLog,
        );
        await tester.pumpWidget(
          SabziWalaApp(
            appState: deps.appState,
            notificationState: deps.notificationState,
          ),
        );
        await deps.appState.bootstrap();
        await tester.pumpAndSettle();

        expect(backend.deviceTokenRegistered, isTrue);

        // Open Orders -> order-2
        await tester.tap(find.byKey(const Key('nav_orders')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('order_card_order-2')));
        await tester.pumpAndSettle();

        // Before complaint: review card is available
        await tester.scrollUntilVisible(
          find.byKey(const Key('verified_review_card')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('verified_review_card')), findsOneWidget);

        // File complaint + attach evidence
        await _tapScrollable(
          tester,
          find.byKey(const Key('file_complaint_button')),
        );
        await tester.enterText(
          find.byKey(const Key('complaint_description_field')),
          'Bruised tomatoes arrived',
        );
        await tester.tap(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.byKey(const Key('attach_evidence_button')),
          ),
        );
        await tester.pumpAndSettle();

        expect(backend.uploadedSignedUrls.length, 1);
        expect(find.byKey(const Key('pending_evidence_item_0')), findsOneWidget);
        expect(find.textContaining(_secretEvidencePath), findsNothing);

        await tester.tap(find.byKey(const Key('complaint_submit_btn')));
        await tester.pumpAndSettle();

        // Signed preview only + raw storage_path never rendered
        expect(find.byKey(const Key('submitted_evidence_ev-2')), findsOneWidget);
        expect(find.textContaining(_secretEvidencePath), findsNothing);

        await _tapScrollable(
          tester,
          find.byKey(const Key('preview_evidence_ev-2')),
        );
        expect(backend.evidenceSignedUrlFetched, isTrue);
        expect(find.byKey(const Key('evidence_preview_dialog')), findsOneWidget);
        expect(find.textContaining(_secretEvidencePath), findsNothing);

        await tester.tap(find.byKey(const Key('evidence_preview_close_btn')));
        await tester.pumpAndSettle();

        // Review is blocked while complaint_open
        await tester.scrollUntilVisible(
          find.byKey(const Key('review_blocked_notice')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('verified_review_card')), findsNothing);
        expect(find.byKey(const Key('review_blocked_notice')), findsOneWidget);

        // Back to HomeShell -> toggle UR RTL
        await tester.pageBack();
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('Open navigation menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('drawer_lang_ur')));
        await tester.pumpAndSettle();

        expect(deps.appState.locale, const Locale('ur'));
        expect(
          Directionality.of(tester.element(find.byKey(const Key('nav_orders')))),
          TextDirection.rtl,
        );
        expect(backend.capturedProfilePatch, {'preferred_language': 'ur'});

        // Sign Out -> DELETE device token MUST run before Auth signOut()
        await tester.tap(find.byIcon(Icons.menu));
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.byKey(const Key('drawer_sign_out')),
          100,
          scrollable: find.descendant(
            of: find.byType(Drawer),
            matching: find.byType(Scrollable),
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('drawer_sign_out')));
        await tester.pumpAndSettle();

        expect(backend.deviceTokenDeleted, isTrue);
        expect(deps.gateway.signOutCount, 1);
        final deleteIdx = eventLog.indexOf('DELETE_DEVICE_TOKEN');
        final signOutIdx = eventLog.indexOf('AUTH_SIGN_OUT');
        expect(deleteIdx, greaterThanOrEqualTo(0));
        expect(signOutIdx, greaterThan(deleteIdx));
        expect(find.byKey(const Key('auth_submit_button')), findsOneWidget);
      },
    );

    testWidgets(
      'Journey 3: Banned & Admin-only gating renders lockout screens with sign-out and blocks shells',
      (tester) async {
        // Banned user lockout
        final bannedBackend = _StatefulE2EBackend(
          authMeJson: buildAuthMeJson(isBanned: true),
        );
        final bannedDeps = _buildAppDependencies(
          backend: bannedBackend,
          initialSession: const AuthSessionInfo(accessToken: 'jwt-banned'),
        );
        await bannedDeps.appState.bootstrap();
        await tester.pumpWidget(
          SabziWalaApp(
            appState: bannedDeps.appState,
            notificationState: bannedDeps.notificationState,
          ),
        );
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('lockout_banned')), findsOneWidget);
        expect(find.byKey(const Key('lockout_sign_out_button')), findsOneWidget);
        expect(find.byKey(const Key('nav_discover')), findsNothing);

        await tester.tap(find.byKey(const Key('lockout_sign_out_button')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('auth_submit_button')), findsOneWidget);

        // Admin-only lockout
        final adminBackend = _StatefulE2EBackend(
          authMeJson: buildAuthMeJson(roles: const ['operational_admin']),
        );
        final adminDeps = _buildAppDependencies(
          backend: adminBackend,
          initialSession: const AuthSessionInfo(accessToken: 'jwt-admin'),
        );
        await adminDeps.appState.bootstrap();
        await tester.pumpWidget(
          SabziWalaApp(
            appState: adminDeps.appState,
            notificationState: adminDeps.notificationState,
          ),
        );
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('lockout_admin_only')), findsOneWidget);
        expect(find.byKey(const Key('lockout_sign_out_button')), findsOneWidget);
        expect(find.byKey(const Key('nav_discover')), findsNothing);
      },
    );
  });
}
