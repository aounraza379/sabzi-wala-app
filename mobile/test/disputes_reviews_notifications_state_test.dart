import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/models/dispute.dart';
import 'package:sabzi_wala/models/notification.dart';
import 'package:sabzi_wala/models/order.dart';
import 'package:sabzi_wala/services/fcm_service.dart';
import 'package:sabzi_wala/state/dispute_review_state.dart';
import 'package:sabzi_wala/state/notification_state.dart';

http.Response _jsonResp(Object body, [int status = 200]) =>
    http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _complaintJson({
  String id = 'comp-1',
  String orderId = 'ord-1',
  String status = 'OPEN',
  String? sellerResponse,
  List<Map<String, dynamic>> evidenceFiles = const [],
}) {
  return {
    'id': id,
    'order_id': orderId,
    'customer_id': 'cust-1',
    'seller_id': 'sell-1',
    'complaint_type': 'SPOILED_ITEM',
    'description': 'Tomatoes were spoiled',
    'seller_response': sellerResponse,
    'status': status,
    'created_at': '2026-12-17T10:00:00Z',
    'updated_at': '2026-12-17T10:05:00Z',
    'evidence_files': evidenceFiles,
  };
}

Map<String, dynamic> _codDiscrepancyJson({
  String id = 'cod-1',
  String orderId = 'ord-1',
  String reportedByRole = 'customer',
  List<Map<String, dynamic>> evidenceFiles = const [],
}) {
  return {
    'id': id,
    'order_id': orderId,
    'reported_by': 'cust-1',
    'reported_by_role': reportedByRole,
    'expected_cash_pkr': '500.00',
    'claimed_cash_pkr': '450.00',
    'description': 'Change short by 50 PKR',
    'status': 'OPEN',
    'created_at': '2026-12-17T10:00:00Z',
    'updated_at': '2026-12-17T10:05:00Z',
    'evidence_files': evidenceFiles,
  };
}

Map<String, dynamic> _notificationJson({
  required String id,
  String targetRole = 'customer',
  String? orderId = 'ord-1',
  bool isRead = false,
  String deepLinkRoute = '/orders/ord-1',
}) {
  return {
    'id': id,
    'user_id': 'u-1',
    'target_role': targetRole,
    'order_id': orderId,
    'title_en': 'Order Update $id',
    'title_ur': 'آرڈر اپ ڈیٹ $id',
    'body_en': 'Body EN $id',
    'body_ur': 'تفصیل $id',
    'deep_link_route': deepLinkRoute,
    'is_read': isRead,
    'read_at': isRead ? '2026-12-17T11:00:00Z' : null,
    'created_at': '2026-12-17T10:00:00Z',
  };
}

void main() {
  group('OrderDetail.isWithinIssueWindow', () {
    OrderDetail buildOrder({
      required String status,
      String? issueWindowEndsAt,
    }) {
      return OrderDetail.fromJson({
        'id': 'ord-1',
        'order_number': 'SW-1001',
        'customer_id': 'c-1',
        'seller_id': 's-1',
        'city_id': 'city-1',
        'shop_name_en': 'Fresh Mart',
        'shop_name_ur': 'فریش مارٹ',
        'order_status': status,
        'payment_status': 'COD_COLLECTED',
        'delivery_status': 'HANDED_OVER',
        'fulfilment_type': 'DELIVERY',
        'schedule_type': 'IMMEDIATE',
        'unavailable_pref': 'ASK_ME_FIRST',
        'phone_masked': false,
        'items_subtotal_pkr': '400.00',
        'delivery_fee_pkr': '50.00',
        'platform_fee_pkr': '10.00',
        'total_cod_due_pkr': '460.00',
        'complaint_open': false,
        'can_review': true,
        'handed_over_at': '2026-12-17T10:00:00Z',
        'issue_window_ends_at': issueWindowEndsAt,
        'created_at': '2026-12-17T09:00:00Z',
        'updated_at': '2026-12-17T10:00:00Z',
      });
    }

    test('returns true within window for DELIVERED_PENDING_CONFIRM & COMPLETED',
        () {
      final now = DateTime.utc(2026, 12, 17, 11, 0, 0);
      final pending = buildOrder(
        status: 'DELIVERED_PENDING_CONFIRM',
        issueWindowEndsAt: '2026-12-17T12:00:00Z',
      );
      final completed = buildOrder(
        status: 'COMPLETED',
        issueWindowEndsAt: '2026-12-17T12:00:00Z',
      );
      expect(pending.isWithinIssueWindow(now), isTrue);
      expect(completed.isWithinIssueWindow(now), isTrue);
    });

    test('returns false when expired, null, or non-handover status', () {
      final after = DateTime.utc(2026, 12, 17, 12, 1, 0);
      final before = DateTime.utc(2026, 12, 17, 11, 0, 0);
      expect(
        buildOrder(
          status: 'COMPLETED',
          issueWindowEndsAt: '2026-12-17T12:00:00Z',
        ).isWithinIssueWindow(after),
        isFalse,
      );
      expect(
        buildOrder(status: 'COMPLETED', issueWindowEndsAt: null)
            .isWithinIssueWindow(before),
        isFalse,
      );
      expect(
        buildOrder(
          status: 'PREPARING',
          issueWindowEndsAt: '2026-12-17T12:00:00Z',
        ).isWithinIssueWindow(before),
        isFalse,
      );
    });
  });

  group('ApiClient M19 endpoints (all 13 methods)', () {
    test('sends expected verbs, paths, query params, and JSON payloads',
        () async {
      final calls = <String>[];
      final bodies = <String, dynamic>{};

      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt-token',
        httpClient: MockClient((req) async {
          final key = '${req.method} ${req.url.path}';
          calls.add(key);
          if (req.body.isNotEmpty) {
            bodies[key] = jsonDecode(req.body);
          }

          if (key == 'POST /api/v1/disputes/evidence/upload-url') {
            return http.Response(
              jsonEncode({
                'bucket': 'dispute-evidence',
                'storage_path': 'orders/ord-1/u-1/abc.jpg',
                'upload_url': 'https://storage.test/upload/abc',
                'token': 'tok-1',
                'expires_in_seconds': 300,
              }),
              200,
            );
          }
          if (key == 'POST /api/v1/orders/ord-1/complaints') {
            return http.Response(jsonEncode(_complaintJson()), 201);
          }
          if (key == 'POST /api/v1/orders/ord-1/cod-discrepancy') {
            return http.Response(jsonEncode(_codDiscrepancyJson()), 201);
          }
          if (key == 'POST /api/v1/orders/ord-1/cod-discrepancy/customer-note') {
            return http.Response(
              jsonEncode(_codDiscrepancyJson(reportedByRole: 'seller')),
              200,
            );
          }
          if (key == 'POST /api/v1/complaints/comp-1/seller-response') {
            return http.Response(
              jsonEncode(_complaintJson(sellerResponse: 'Packed fresh')),
              200,
            );
          }
          if (key == 'GET /api/v1/disputes/evidence/ev-1/signed-url') {
            return http.Response(
              jsonEncode({
                'evidence_id': 'ev-1',
                'bucket': 'dispute-evidence',
                'storage_path': 'orders/ord-1/u-1/abc.jpg',
                'signed_url': 'https://storage.test/signed/ev-1',
                'expires_in_seconds': 300,
              }),
              200,
            );
          }
          if (key == 'DELETE /api/v1/disputes/evidence/ev-1') {
            return http.Response(
              jsonEncode({'deleted': true, 'evidence_id': 'ev-1'}),
              200,
            );
          }
          if (key == 'POST /api/v1/orders/ord-1/review') {
            return http.Response(
              jsonEncode({
                'id': 'rev-1',
                'order_id': 'ord-1',
                'customer_id': 'cust-1',
                'seller_id': 'sell-1',
                'rating': 5,
                'comment_text': 'Very fresh produce',
                'image_paths': ['orders/ord-1/u-1/img.jpg'],
                'moderation_status': 'VISIBLE',
                'created_at': '2026-12-17T11:00:00Z',
              }),
              201,
            );
          }
          if (key == 'GET /api/v1/notifications') {
            expect(req.url.queryParameters['limit'], '30');
            expect(req.url.queryParameters['offset'], '0');
            expect(req.url.queryParameters['target_role'], 'customer');
            return _jsonResp({
              'items': [_notificationJson(id: 'n-1')],
              'total': 1,
              'limit': 30,
              'offset': 0,
              'has_more': false,
              'unread_count': 1,
            });
          }
          if (key == 'PATCH /api/v1/notifications/n-1/read') {
            return http.Response(
              jsonEncode({
                'id': 'n-1',
                'is_read': true,
                'read_at': '2026-12-17T11:05:00Z',
              }),
              200,
            );
          }
          if (key == 'POST /api/v1/notifications/read-all') {
            expect(req.url.queryParameters['target_role'], 'customer');
            return http.Response(
              jsonEncode({
                'marked_count': 2,
                'target_role': 'customer',
                'read_at': '2026-12-17T11:06:00Z',
              }),
              200,
            );
          }
          if (key == 'POST /api/v1/account/device-tokens') {
            return http.Response(
              jsonEncode({
                'id': 'dt-1',
                'user_id': 'u-1',
                'fcm_token': 'fcm-token-1234567890',
                'platform': 'android',
                'is_active': true,
                'last_seen_at': '2026-12-17T11:00:00Z',
                'created_at': '2026-12-17T11:00:00Z',
              }),
              200,
            );
          }
          if (key == 'DELETE /api/v1/account/device-tokens/dt-1') {
            return http.Response(
              jsonEncode({'id': 'dt-1', 'is_active': false}),
              200,
            );
          }
          return http.Response('{}', 404);
        }),
      );

      final uploadUrl = await client.createDisputeEvidenceUploadUrl(
        mimeType: 'image/jpeg',
        fileSizeBytes: 1024,
        orderId: 'ord-1',
      );
      expect(uploadUrl.storagePath, 'orders/ord-1/u-1/abc.jpg');

      const evInput = DisputeEvidenceFileInput(
        storagePath: 'orders/ord-1/u-1/abc.jpg',
        mimeType: 'image/jpeg',
        fileSizeBytes: 1024,
      );

      final complaint = await client.createOrderComplaint(
        'ord-1',
        complaintType: 'SPOILED_ITEM',
        description: 'Tomatoes were spoiled',
        evidenceFiles: const [evInput],
      );
      expect(complaint.id, 'comp-1');

      final cod = await client.createCodDiscrepancy(
        'ord-1',
        claimedCashPkr: 450,
        description: 'Change short by 50 PKR',
        evidenceFiles: const [evInput],
      );
      expect(cod.claimedCashPkr, 450.0);
      expect(
        bodies['POST /api/v1/orders/ord-1/cod-discrepancy']['claimed_cash_pkr'],
        '450.00',
      );

      final noted = await client.addCodDiscrepancyCustomerNote(
        'ord-1',
        note: 'I paid full amount',
      );
      expect(noted.reportedByRole, 'seller');

      final responded = await client.submitComplaintSellerResponse(
        'comp-1',
        sellerResponse: 'Packed fresh',
      );
      expect(responded.sellerResponse, 'Packed fresh');

      final signed = await client.getDisputeEvidenceSignedUrl('ev-1');
      expect(signed.signedUrl, 'https://storage.test/signed/ev-1');

      final deleted = await client.deleteDisputeEvidence('ev-1');
      expect(deleted.deleted, isTrue);

      final review = await client.createOrderReview(
        'ord-1',
        rating: 5,
        commentText: 'Very fresh produce',
        imagePaths: const ['orders/ord-1/u-1/img.jpg'],
      );
      expect(review.rating, 5);

      // Verify limit > 30 is clamped to 30
      final page = await client.getNotifications(
        targetRole: 'customer',
        limit: 99,
        offset: -5,
      );
      expect(page.unreadCount, 1);

      final readOne = await client.markNotificationRead('n-1');
      expect(readOne.isRead, isTrue);

      final readAll =
          await client.markAllNotificationsRead(targetRole: 'customer');
      expect(readAll.markedCount, 2);

      final dt = await client.upsertDeviceToken(
        fcmToken: 'fcm-token-1234567890',
        platform: 'android',
      );
      expect(dt.id, 'dt-1');

      final dtDel = await client.deleteDeviceToken('dt-1');
      expect(dtDel.isActive, isFalse);

      expect(calls.length, 13);
    });
  });

  group('DisputeReviewState', () {
    test('uploads evidence, enforces 5 MB & MIME limits, previews & deletes',
        () async {
      var putCalled = false;
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt',
        signedUrlUploader: (url, bytes, mime) async {
          putCalled = true;
          expect(url, 'https://storage.test/upload/1');
          expect(mime, 'image/png');
        },
        httpClient: MockClient((req) async {
          if (req.url.path == '/api/v1/disputes/evidence/upload-url') {
            return http.Response(
              jsonEncode({
                'bucket': 'dispute-evidence',
                'storage_path': 'orders/ord-1/u-1/pic.png',
                'upload_url': 'https://storage.test/upload/1',
                'expires_in_seconds': 300,
              }),
              200,
            );
          }
          if (req.url.path == '/api/v1/orders/ord-1/complaints') {
            return http.Response(
              jsonEncode(
                _complaintJson(
                  evidenceFiles: [
                    {
                      'id': 'ev-1',
                      'complaint_id': 'comp-1',
                      'uploaded_by': 'u-1',
                      'storage_path': 'orders/ord-1/u-1/pic.png',
                      'mime_type': 'image/png',
                      'file_size_bytes': 128,
                      'created_at': '2026-12-17T10:00:00Z',
                    },
                  ],
                ),
              ),
              201,
            );
          }
          if (req.url.path == '/api/v1/disputes/evidence/ev-1/signed-url') {
            return http.Response(
              jsonEncode({
                'evidence_id': 'ev-1',
                'bucket': 'dispute-evidence',
                'storage_path': 'orders/ord-1/u-1/pic.png',
                'signed_url': 'https://storage.test/signed/ev-1',
                'expires_in_seconds': 300,
              }),
              200,
            );
          }
          if (req.url.path == '/api/v1/disputes/evidence/ev-1' &&
              req.method == 'DELETE') {
            return http.Response(
              jsonEncode({'deleted': true, 'evidence_id': 'ev-1'}),
              200,
            );
          }
          return http.Response('{}', 404);
        }),
      );

      final state = DisputeReviewState(
        apiClient: client,
        isAuthenticated: true,
      );

      // Oversized file (> 5 MB) rejected locally
      final oversized = await state.uploadEvidence(
        bytes: List<int>.filled(kMaxDisputeEvidenceBytes + 1, 1),
        mimeType: 'image/png',
        orderId: 'ord-1',
      );
      expect(oversized, isNull);
      expect(state.errorCode, 'FILE_TOO_LARGE');

      // Unsupported MIME rejected locally
      final badMime = await state.uploadEvidence(
        bytes: const [1, 2, 3],
        mimeType: 'video/mp4',
        orderId: 'ord-1',
      );
      expect(badMime, isNull);
      expect(state.errorCode, 'UNSUPPORTED_MEDIA_TYPE');

      // Valid upload succeeds
      final uploaded = await state.uploadEvidence(
        bytes: const [1, 2, 3, 4],
        mimeType: 'image/png',
        orderId: 'ord-1',
      );
      expect(uploaded, isNotNull);
      expect(putCalled, isTrue);

      // Submit complaint with evidence
      final complaint = await state.submitComplaint(
        'ord-1',
        complaintType: 'SPOILED_ITEM',
        description: 'Spoiled',
        evidenceFiles: [uploaded!],
      );
      expect(complaint?.evidenceFiles.length, 1);

      // Fetch signed preview URL
      final signed = await state.fetchEvidenceSignedUrl('ev-1');
      expect(signed?.signedUrl, 'https://storage.test/signed/ev-1');
      expect(state.cachedSignedUrl('ev-1'), isNotNull);

      // Delete evidence removes it from cached complaint & signed URL cache
      final deleted = await state.deleteEvidence('ev-1');
      expect(deleted, isTrue);
      expect(state.complaintForOrder('ord-1')?.evidenceFiles, isEmpty);
      expect(state.cachedSignedUrl('ev-1'), isNull);

      // Sign-out clears state
      state.setAuthenticated(false);
      expect(state.complaintForOrder('ord-1'), isNull);
    });

    test('surfaces 409/422 ApiError codes without crashing', () async {
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt',
        httpClient: MockClient((req) async {
          if (req.url.path == '/api/v1/orders/ord-1/complaints') {
            return http.Response(
              jsonEncode({
                'error': {
                  'code': 'CONFLICT',
                  'message': 'Complaint already exists for this order.',
                },
              }),
              409,
            );
          }
          if (req.url.path == '/api/v1/orders/ord-1/review') {
            return http.Response(
              jsonEncode({
                'error': {
                  'code': 'VALIDATION_ERROR',
                  'message': 'Review blocked while complaint is open.',
                },
              }),
              422,
            );
          }
          return http.Response('{}', 404);
        }),
      );

      final state = DisputeReviewState(
        apiClient: client,
        isAuthenticated: true,
      );

      final comp = await state.submitComplaint(
        'ord-1',
        complaintType: 'OTHER',
        description: 'Duplicate',
      );
      expect(comp, isNull);
      expect(state.errorCode, 'CONFLICT');

      final rev = await state.submitReview('ord-1', rating: 5);
      expect(rev, isNull);
      expect(state.errorCode, 'VALIDATION_ERROR');
    });
  });

  group('NotificationState & FcmService', () {
    test('registers FCM token on sign-in, paginates, marks read, deactivates',
        () async {
      String? deletedTokenId;
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt',
        httpClient: MockClient((req) async {
          if (req.method == 'POST' &&
              req.url.path == '/api/v1/account/device-tokens') {
            return http.Response(
              jsonEncode({
                'id': 'dt-99',
                'user_id': 'u-1',
                'fcm_token': 'fcm-token-abcdef123456',
                'platform': 'android',
                'is_active': true,
                'last_seen_at': '2026-12-17T10:00:00Z',
                'created_at': '2026-12-17T10:00:00Z',
              }),
              200,
            );
          }
          if (req.method == 'DELETE' &&
              req.url.path == '/api/v1/account/device-tokens/dt-99') {
            deletedTokenId = 'dt-99';
            return http.Response(
              jsonEncode({'id': 'dt-99', 'is_active': false}),
              200,
            );
          }
          if (req.method == 'GET' && req.url.path == '/api/v1/notifications') {
            final offset = int.parse(req.url.queryParameters['offset'] ?? '0');
            if (offset == 0) {
              return _jsonResp({
                'items': [_notificationJson(id: 'n-1', isRead: false)],
                'total': 2,
                'limit': 1,
                'offset': 0,
                'has_more': true,
                'unread_count': 2,
              });
            }
            return _jsonResp({
              'items': [_notificationJson(id: 'n-2', isRead: false)],
              'total': 2,
              'limit': 1,
              'offset': 1,
              'has_more': false,
              'unread_count': 2,
            });
          }
          if (req.method == 'PATCH' &&
              req.url.path == '/api/v1/notifications/n-1/read') {
            return http.Response(
              jsonEncode({
                'id': 'n-1',
                'is_read': true,
                'read_at': '2026-12-17T10:10:00Z',
              }),
              200,
            );
          }
          if (req.method == 'POST' &&
              req.url.path == '/api/v1/notifications/read-all') {
            return http.Response(
              jsonEncode({
                'marked_count': 1,
                'target_role': 'customer',
                'read_at': '2026-12-17T10:15:00Z',
              }),
              200,
            );
          }
          return http.Response('{}', 404);
        }),
      );

      final fcm = FcmService(
        tokenProvider: () async => 'fcm-token-abcdef123456',
        platform: 'android',
      );
      final state = NotificationState(
        apiClient: client,
        fcmService: fcm,
      );

      await state.onSignedIn(targetRole: 'customer');
      expect(state.registeredDeviceToken?.id, 'dt-99');
      expect(fcm.activeTokenId, 'dt-99');
      expect(state.items.length, 1);
      expect(state.unreadCount, 2);
      expect(state.hasMore, isTrue);

      await state.loadMore(limit: 1);
      expect(state.items.length, 2);
      expect(state.hasMore, isFalse);

      await state.markRead('n-1');
      expect(state.unreadCount, 1);
      expect(state.items.first.isRead, isTrue);

      await state.markAllRead();
      expect(state.unreadCount, 0);
      expect(state.items.every((n) => n.isRead), isTrue);

      await state.deactivateDeviceTokenBeforeSignOut();
      expect(deletedTokenId, 'dt-99');
      expect(fcm.activeTokenId, isNull);
    });

    test('default FcmService is no-op without network calls', () async {
      var called = false;
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt',
        httpClient: MockClient((_) async {
          called = true;
          return http.Response('{}', 200);
        }),
      );
      final fcm = FcmService();
      expect(await fcm.registerToken(client), isNull);
      expect(await fcm.deactivateToken(client), isFalse);
      expect(called, isFalse);
    });

    test('parses deep links for customer orders & seller complaints', () {
      final sellerComplaint = AppNotification.fromJson(
        _notificationJson(
          id: 'n-s1',
          targetRole: 'seller',
          orderId: 'ord-55',
          deepLinkRoute: '/seller/orders/ord-55/complaints/comp-77',
        ),
      );
      final parsedSeller = NotificationState.parseDeepLink(sellerComplaint);
      expect(parsedSeller.type, NotificationLinkTargetType.sellerOrder);
      expect(parsedSeller.orderId, 'ord-55');
      expect(parsedSeller.complaintId, 'comp-77');

      final customerOrder = AppNotification.fromJson(
        _notificationJson(
          id: 'n-c1',
          targetRole: 'customer',
          orderId: 'ord-12',
          deepLinkRoute: '/orders/ord-12',
        ),
      );
      final parsedCustomer = NotificationState.parseDeepLink(customerOrder);
      expect(parsedCustomer.type, NotificationLinkTargetType.customerOrder);
      expect(parsedCustomer.orderId, 'ord-12');

      final fallbackSeller = AppNotification.fromJson(
        _notificationJson(
          id: 'n-s2',
          targetRole: 'seller',
          orderId: 'ord-99',
          deepLinkRoute: '',
        ),
      );
      final parsedFallback = NotificationState.parseDeepLink(fallbackSeller);
      expect(parsedFallback.type, NotificationLinkTargetType.sellerOrder);
      expect(parsedFallback.orderId, 'ord-99');
    });
  });
}
