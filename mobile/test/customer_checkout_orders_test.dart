import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/services/auth_service.dart';

import 'fakes.dart';

http.Response _jsonRes(Object data, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(data)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _buildOrderDetailJson({
  String id = 'order-1',
  String orderStatus = 'PLACED',
  String paymentStatus = 'COD_PENDING',
  String deliveryStatus = 'PENDING',
  bool phoneMasked = true,
  String? contactPhone,
  List<Map<String, dynamic>> activeProposals = const [],
}) {
  return <String, dynamic>{
    'id': id,
    'order_number': 'SW-2026-0001',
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
    'unavailable_pref': 'REMOVE_AND_DELIVER_REST',
    'contact_phone': contactPhone,
    'phone_masked': phoneMasked,
    'items_subtotal_pkr': '180.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '10.00',
    'commission_rate_bps': 500,
    'commission_amount_pkr': '9.00',
    'total_cod_due_pkr': '240.00',
    'complaint_open': false,
    'can_review': false,
    'prep_cancel_used': false,
    'created_at': '2026-12-17T10:00:00Z',
    'updated_at': '2026-12-17T10:00:00Z',
    'items': [
      {
        'id': 'snap-1',
        'listing_id': 'list-1',
        'snapshot_name_en': 'Red Potato',
        'snapshot_name_ur': 'لال آلو',
        'snapshot_unit_type': 'KG',
        'snapshot_unit_price_pkr': '90.00',
        'original_quantity': '2.000',
        'original_line_total_pkr': '180.00',
        'active_quantity': '2.000',
        'active_line_total_pkr': '180.00',
        'line_status': 'ACTIVE',
      }
    ],
    'status_history': [
      {
        'id': 'hist-1',
        'to_order_status': orderStatus,
        'to_payment_status': paymentStatus,
        'to_delivery_status': deliveryStatus,
        'actor_role': 'customer',
        'created_at': '2026-12-17T10:00:00Z',
      }
    ],
    'active_proposals': activeProposals,
  };
}

void main() {
  group('Customer Checkout & Order Tracking', () {
    testWidgets(
        'checkout creates order with Idempotency-Key and order detail supports OP-05 & cancel',
        (tester) async {
      String? capturedIdempotencyKey;
      Map<String, dynamic>? capturedOrderBody;
      String? capturedProposalDecision;
      bool cancelCalled = false;

      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-customer'),
        handler: (request) async {
          if (request.url.path == '/api/v1/auth/me') {
            return _jsonRes(buildAuthMeJson());
          }
          if (request.url.path == '/api/v1/cart') {
            return _jsonRes({
              'cart_id': 'cart-1',
              'seller': {
                'id': 'seller-1',
                'shop_name_en': 'Fresh Mandi',
                'shop_name_ur': 'فریش منڈی',
                'verification_status': 'VERIFIED_ACTIVE',
                'pickup_enabled': true,
                'delivery_enabled': true,
                'default_delivery_fee_pkr': '50.00',
                'is_currently_open': true,
              },
              'fulfilment_type': 'DELIVERY',
              'items': [
                {
                  'listing_id': 'list-1',
                  'title_en': 'Red Potato',
                  'title_ur': 'لال آلو',
                  'unit_type': 'KG',
                  'unit_price_pkr': '90.00',
                  'quantity': '2.000',
                  'line_total_pkr': '180.00',
                  'stock_mode': 'UNLIMITED',
                  'effective_is_available': true,
                  'is_quantity_available': true,
                }
              ],
              'items_subtotal_pkr': '180.00',
              'delivery_fee_pkr': '50.00',
              'platform_fee_pkr': '10.00',
              'estimated_total_pkr': '240.00',
              'meets_min_order': true,
              'has_unavailable_items': false,
            });
          }
          if (request.url.path == '/api/v1/account/addresses') {
            return _jsonRes({
              'items': [
                {
                  'id': 'addr-1',
                  'user_id': '11111111-1111-4111-8111-111111111111',
                  'city_id': 'city-1',
                  'area_id': 'area-1',
                  'area_name_en': 'D-Ground',
                  'label': 'Home',
                  'street_address': 'House 12, Street 4',
                  'lat': 31.41,
                  'lng': 73.11,
                  'is_default': true,
                  'created_at': '2026-12-01T10:00:00Z',
                }
              ],
            });
          }
          if (request.url.path == '/api/v1/orders' && request.method == 'POST') {
            capturedIdempotencyKey = request.headers['Idempotency-Key'];
            capturedOrderBody =
                jsonDecode(request.body) as Map<String, dynamic>;
            return _jsonRes(
              _buildOrderDetailJson(
                orderStatus: 'PLACED',
                phoneMasked: true,
                activeProposals: [
                  {
                    'id': 'prop-1',
                    'proposal_type': 'UNAVAILABLE_ITEMS',
                    'origin_state': 'PLACED',
                    'initiated_by': 'seller-user',
                    'status': 'PENDING',
                    'proposed_subtotal_pkr': '90.00',
                    'reason_note': 'Only 1kg available',
                    'expires_at': '2026-12-17T10:30:00Z',
                    'created_at': '2026-12-17T10:05:00Z',
                    'items': const [],
                  }
                ],
              ),
              201,
            );
          }
          if (request.url.path == '/api/v1/orders' && request.method == 'GET') {
            return _jsonRes({
              'items': const [],
              'total': 0,
              'limit': 30,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path == '/api/v1/orders/order-1' &&
              request.method == 'GET') {
            return _jsonRes(
              _buildOrderDetailJson(
                orderStatus: 'PLACED',
                phoneMasked: true,
                activeProposals: [
                  {
                    'id': 'prop-1',
                    'proposal_type': 'UNAVAILABLE_ITEMS',
                    'origin_state': 'PLACED',
                    'initiated_by': 'seller-user',
                    'status': 'PENDING',
                    'proposed_subtotal_pkr': '90.00',
                    'reason_note': 'Only 1kg available',
                    'expires_at': '2026-12-17T10:30:00Z',
                    'created_at': '2026-12-17T10:05:00Z',
                    'items': const [],
                  }
                ],
              ),
            );
          }
          if (request.url.path ==
              '/api/v1/orders/order-1/unavailable-proposal/respond') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            capturedProposalDecision = body['decision'] as String?;
            return _jsonRes(
              _buildOrderDetailJson(
                orderStatus: 'ACCEPTED',
                phoneMasked: false,
                contactPhone: '+923001234567',
              ),
            );
          }
          if (request.url.path == '/api/v1/orders/order-1/cancel') {
            cancelCalled = true;
            return _jsonRes(
              _buildOrderDetailJson(
                orderStatus: 'CANCELLED',
                deliveryStatus: 'CANCELLED',
                phoneMasked: true,
              ),
            );
          }
          return http.Response('{}', 200);
        },
      );

      await harness.appState.bootstrap();
      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      // Open Cart tab -> Proceed to Checkout
      await tester.tap(find.byKey(const Key('nav_cart')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('proceed_to_checkout_button')));
      await tester.pumpAndSettle();

      // Select REMOVE_AND_DELIVER_REST & place order
      await tester.tap(find.byKey(const Key('pref_remove_rest')));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(ListView), const Offset(0, -400));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('place_order_button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('cod_confirm_dialog')), findsOneWidget);
      await tester.tap(find.byKey(const Key('cod_confirm_submit_button')));
      await tester.pumpAndSettle();

      expect(capturedIdempotencyKey, isNotNull);
      expect(capturedIdempotencyKey!.length, greaterThan(10));
      expect(capturedOrderBody?['schedule_type'], 'IMMEDIATE');
      expect(
        capturedOrderBody?['unavailable_pref'],
        'REMOVE_AND_DELIVER_REST',
      );
      expect(capturedOrderBody?['delivery_address_id'], 'addr-1');

      // On OrderDetailScreen: 3 status dimensions + masked phone + OP-05 proposal
      expect(find.byKey(const Key('status_order')), findsOneWidget);
      expect(find.byKey(const Key('status_payment')), findsOneWidget);
      expect(find.byKey(const Key('status_delivery')), findsOneWidget);
      expect(
        find.textContaining('Contact number masked until active fulfilment'),
        findsOneWidget,
      );

      // Approve OP-05 proposal -> phone unmasked
      await tester.tap(find.byKey(const Key('approve_proposal_prop-1')));
      await tester.pumpAndSettle();
      expect(capturedProposalDecision, 'APPROVE');
      expect(find.text('+923001234567'), findsOneWidget);

      // Cancel order
      await tester.drag(find.byType(ListView), const Offset(0, -400));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('cancel_order_button')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm_cancel_submit')));
      await tester.pumpAndSettle();

      expect(cancelCalled, isTrue);
      expect(find.text('Order: CANCELLED'), findsOneWidget);
    });

    testWidgets(
        'confirm_received_button only renders for DELIVERED_PENDING_CONFIRM and calls confirm-received',
        (tester) async {
      bool confirmReceivedCalled = false;

      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-customer'),
        handler: (request) async {
          if (request.url.path == '/api/v1/auth/me') {
            return _jsonRes(buildAuthMeJson());
          }
          if (request.url.path == '/api/v1/orders' && request.method == 'GET') {
            final group = request.url.queryParameters['status_group'];
            if (group == 'active') {
              return _jsonRes({
                'items': [
                  {
                    'id': 'order-ofd',
                    'order_number': 'SW-2026-0002',
                    'seller_id': 'seller-1',
                    'shop_name_en': 'Fresh Mandi',
                    'shop_name_ur': 'فریش منڈی',
                    'order_status': 'OUT_FOR_DELIVERY',
                    'payment_status': 'COD_PENDING',
                    'delivery_status': 'IN_TRANSIT',
                    'fulfilment_type': 'DELIVERY',
                    'schedule_type': 'IMMEDIATE',
                    'items_subtotal_pkr': '180.00',
                    'delivery_fee_pkr': '50.00',
                    'platform_fee_pkr': '10.00',
                    'total_cod_due_pkr': '240.00',
                    'item_count': 1,
                    'complaint_open': false,
                    'phone_masked': false,
                    'created_at': '2026-12-17T10:00:00Z',
                    'updated_at': '2026-12-17T10:00:00Z',
                  },
                  {
                    'id': 'order-dpc',
                    'order_number': 'SW-2026-0003',
                    'seller_id': 'seller-1',
                    'shop_name_en': 'Fresh Mandi',
                    'shop_name_ur': 'فریش منڈی',
                    'order_status': 'DELIVERED_PENDING_CONFIRM',
                    'payment_status': 'COD_COLLECTED',
                    'delivery_status': 'HANDED_OVER',
                    'fulfilment_type': 'DELIVERY',
                    'schedule_type': 'IMMEDIATE',
                    'items_subtotal_pkr': '180.00',
                    'delivery_fee_pkr': '50.00',
                    'platform_fee_pkr': '10.00',
                    'total_cod_due_pkr': '240.00',
                    'item_count': 1,
                    'complaint_open': false,
                    'phone_masked': false,
                    'created_at': '2026-12-17T10:00:00Z',
                    'updated_at': '2026-12-17T10:00:00Z',
                  },
                ],
                'total': 2,
                'limit': 30,
                'offset': 0,
                'has_more': false,
              });
            }
            return _jsonRes({
              'items': const [],
              'total': 0,
              'limit': 30,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path == '/api/v1/orders/order-ofd') {
            return _jsonRes(
              _buildOrderDetailJson(
                id: 'order-ofd',
                orderStatus: 'OUT_FOR_DELIVERY',
                paymentStatus: 'COD_PENDING',
                deliveryStatus: 'IN_TRANSIT',
                phoneMasked: false,
                contactPhone: '+923001234567',
              ),
            );
          }
          if (request.url.path == '/api/v1/orders/order-dpc') {
            return _jsonRes(
              _buildOrderDetailJson(
                id: 'order-dpc',
                orderStatus: 'DELIVERED_PENDING_CONFIRM',
                paymentStatus: 'COD_COLLECTED',
                deliveryStatus: 'HANDED_OVER',
                phoneMasked: false,
                contactPhone: '+923001234567',
              ),
            );
          }
          if (request.url.path == '/api/v1/orders/order-dpc/confirm-received') {
            confirmReceivedCalled = true;
            return _jsonRes(
              _buildOrderDetailJson(
                id: 'order-dpc',
                orderStatus: 'COMPLETED',
                paymentStatus: 'COD_COLLECTED',
                deliveryStatus: 'HANDED_OVER',
                phoneMasked: false,
                contactPhone: '+923001234567',
              ),
            );
          }
          return _jsonRes(const <String, dynamic>{});
        },
      );

      await harness.appState.bootstrap();
      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      // Open Orders tab
      await tester.tap(find.byKey(const Key('nav_orders')));
      await tester.pumpAndSettle();

      // OUT_FOR_DELIVERY should NOT show confirm_received_button
      await tester.tap(find.byKey(const Key('order_card_order-ofd')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('confirm_received_button')), findsNothing);

      // Back to Orders -> open DELIVERED_PENDING_CONFIRM
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('order_card_order-dpc')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('confirm_received_button')), findsOneWidget);

      await tester.drag(find.byType(ListView), const Offset(0, -400));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm_received_button')));
      await tester.pumpAndSettle();
      expect(confirmReceivedCalled, isTrue);
      expect(find.text('Order: COMPLETED'), findsOneWidget);
    });
  });
}
