import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/screens/customer/order_detail_screen.dart';
import 'package:sabzi_wala/screens/seller_order_detail_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/notification_state.dart';

import 'fakes.dart';

http.Response _jsonResp(Object body, [int status = 200]) =>
    http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _notifJson({
  required String id,
  required String targetRole,
  required String titleEn,
  required String titleUr,
  required String bodyEn,
  required String bodyUr,
  required String deepLinkRoute,
  String? orderId = 'ord-1',
  bool isRead = false,
}) {
  return {
    'id': id,
    'user_id': '11111111-1111-4111-8111-111111111111',
    'target_role': targetRole,
    'order_id': orderId,
    'title_en': titleEn,
    'title_ur': titleUr,
    'body_en': bodyEn,
    'body_ur': bodyUr,
    'deep_link_route': deepLinkRoute,
    'is_read': isRead,
    'read_at': isRead ? '2026-12-17T12:00:00Z' : null,
    'created_at': '2026-12-17T11:00:00Z',
  };
}

Map<String, dynamic> _orderJson(String id) {
  return {
    'id': id,
    'order_number': 'SW-9001',
    'customer_id': '11111111-1111-4111-8111-111111111111',
    'seller_id': 's-1',
    'city_id': 'c-1',
    'shop_name_en': 'Sabzi Point',
    'shop_name_ur': 'سبزی پوائنٹ',
    'order_status': 'COMPLETED',
    'payment_status': 'COD_COLLECTED',
    'delivery_status': 'HANDED_OVER',
    'fulfilment_type': 'DELIVERY',
    'schedule_type': 'IMMEDIATE',
    'unavailable_pref': 'ASK_ME_FIRST',
    'phone_masked': false,
    'items_subtotal_pkr': '300.00',
    'delivery_fee_pkr': '40.00',
    'platform_fee_pkr': '10.00',
    'commission_rate_bps': 500,
    'commission_amount_pkr': '15.00',
    'total_cod_due_pkr': '350.00',
    'complaint_open': true,
    'can_review': false,
    'created_at': '2026-12-17T10:00:00Z',
    'updated_at': '2026-12-17T11:00:00Z',
    'items': const [],
    'stock_movements': const [],
    'status_history': const [],
    'active_proposals': const [],
  };
}

void main() {
  testWidgets(
      'HomeShell shows unread badge, NotificationsScreen displays EN/UR items, marks read & deep-links',
      (tester) async {
    var markOneCalled = false;
    var markAllCalled = false;

    final harness = TestHarness(
      initialSession: const AuthSessionInfo(
        accessToken: 'jwt-valid',
        email: 'ali@example.com',
      ),
      handler: (req) async {
        if (req.url.path == '/api/v1/auth/me') {
          return http.Response(
            jsonEncode(
              buildAuthMeJson(
                roles: const ['customer', 'seller'],
                sellerStatus: 'APPROVED',
                sellerId: 's-1',
              ),
            ),
            200,
          );
        }
        if (req.url.path == '/api/v1/cities') {
          return http.Response(jsonEncode({'items': const []}), 200);
        }
        if (req.url.path == '/api/v1/notifications' && req.method == 'GET') {
          final role = req.url.queryParameters['target_role'] ?? 'customer';
          if (role == 'seller') {
            return _jsonResp({
              'items': [
                _notifJson(
                  id: 'n-s1',
                  targetRole: 'seller',
                  titleEn: 'New Complaint Filed',
                  titleUr: 'نئی شکایت درج ہوئی',
                  bodyEn: 'Complaint on SW-9001',
                  bodyUr: 'SW-9001 پر شکایت',
                  deepLinkRoute: '/seller/orders/ord-9/complaints/comp-9',
                  orderId: 'ord-9',
                ),
              ],
              'total': 1,
              'limit': 30,
              'offset': 0,
              'has_more': false,
              'unread_count': 1,
            });
          }
          return _jsonResp({
            'items': [
              _notifJson(
                id: 'n-c1',
                targetRole: 'customer',
                titleEn: 'Order Delivered',
                titleUr: 'آرڈر پہنچ گیا',
                bodyEn: 'Your order SW-9001 was delivered',
                bodyUr: 'آپ کا آرڈر SW-9001 پہنچ گیا ہے',
                deepLinkRoute: '/orders/ord-9',
                orderId: 'ord-9',
              ),
              _notifJson(
                id: 'n-c2',
                targetRole: 'customer',
                titleEn: 'Second Alert',
                titleUr: 'دوسری اطلاع',
                bodyEn: 'Second body EN',
                bodyUr: 'دوسری تفصیل',
                deepLinkRoute: '/orders/ord-9',
                orderId: 'ord-9',
              ),
            ],
            'total': 2,
            'limit': 30,
            'offset': 0,
            'has_more': false,
            'unread_count': 2,
          });
        }
        if (req.method == 'PATCH' &&
            req.url.path == '/api/v1/notifications/n-c1/read') {
          markOneCalled = true;
          return http.Response(
            jsonEncode({
              'id': 'n-c1',
              'is_read': true,
              'read_at': '2026-12-17T12:00:00Z',
            }),
            200,
          );
        }
        if (req.method == 'PATCH' &&
            req.url.path == '/api/v1/notifications/n-s1/read') {
          return http.Response(
            jsonEncode({
              'id': 'n-s1',
              'is_read': true,
              'read_at': '2026-12-17T12:00:00Z',
            }),
            200,
          );
        }
        if (req.method == 'POST' &&
            req.url.path == '/api/v1/notifications/read-all') {
          markAllCalled = true;
          return http.Response(
            jsonEncode({
              'marked_count': 1,
              'target_role': 'customer',
              'read_at': '2026-12-17T12:01:00Z',
            }),
            200,
          );
        }
        if (req.url.path == '/api/v1/orders/ord-9') {
          return _jsonResp(_orderJson('ord-9'));
        }
        if (req.url.path == '/api/v1/seller/orders/ord-9') {
          return _jsonResp(_orderJson('ord-9'));
        }
        return http.Response(jsonEncode({'ok': true}), 200);
      },
    );

    final notifState = NotificationState(
      apiClient: harness.apiClient,
      isAuthenticated: true,
    );

    await tester.pumpWidget(
      SabziWalaApp(
        appState: harness.appState,
        notificationState: notifState,
      ),
    );
    await harness.appState.bootstrap();
    await tester.pumpAndSettle();

    // Dual-role seller defaults to Seller Mode (unread_count=1); switch to Customer Mode (unread_count=2)
    expect(harness.appState.mode, AppMode.seller);
    expect(find.byKey(const Key('home_notifications_button')), findsOneWidget);
    expect(find.text('1'), findsOneWidget);

    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('drawer_customer_mode')));
    await tester.pumpAndSettle();

    // Unread badge shows 2 on HomeShell in Customer Mode
    expect(find.byKey(const Key('home_notifications_button')), findsOneWidget);
    expect(find.text('2'), findsOneWidget);

    // Open NotificationsScreen
    await tester.tap(find.byKey(const Key('home_notifications_button')));
    await tester.pumpAndSettle();

    // English localized strings shown
    expect(find.text('Order Delivered'), findsOneWidget);
    expect(find.text('Your order SW-9001 was delivered'), findsOneWidget);

    // Switch locale to Urdu and verify Urdu localized strings
    await harness.appState.setLocale(const Locale('ur'));
    await tester.pumpAndSettle();
    expect(find.text('آرڈر پہنچ گیا'), findsOneWidget);
    expect(find.text('آپ کا آرڈر SW-9001 پہنچ گیا ہے'), findsOneWidget);

    // Switch back to English for clear assertions
    await harness.appState.setLocale(const Locale('en'));
    await tester.pumpAndSettle();

    // Tap first unread notification -> marks read and deep-links to OrderDetailScreen
    await tester.tap(find.byKey(const Key('notification_item_n-c1')));
    await tester.pumpAndSettle();

    expect(markOneCalled, isTrue);
    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(notifState.unreadCount, 1);

    // Navigate back and mark all read
    Navigator.of(tester.element(find.byType(OrderDetailScreen))).pop();
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('notifications_mark_all_read_btn')));
    await tester.pumpAndSettle();
    expect(markAllCalled, isTrue);
    expect(notifState.unreadCount, 0);

    // Switch notification role filter to seller and deep-link to SellerOrderDetailScreen
    await tester.tap(find.byKey(const Key('notif_role_seller')));
    await tester.pumpAndSettle();
    expect(find.text('New Complaint Filed'), findsOneWidget);

    await tester.tap(find.byKey(const Key('notification_item_n-s1')));
    await tester.pumpAndSettle();
    expect(find.byType(SellerOrderDetailScreen), findsOneWidget);
  });
}
