import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:provider/provider.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/screens/seller_catalogue_screen.dart';
import 'package:sabzi_wala/screens/seller_order_detail_screen.dart';
import 'package:sabzi_wala/screens/seller_orders_screen.dart';
import 'package:sabzi_wala/state/seller_state.dart';

import 'fakes.dart';

http.Response _jsonResponse(Object body, [int status = 200]) {
  return http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    status,
    headers: const {'content-type': 'application/json; charset=utf-8'},
  );
}

Map<String, dynamic> _listingJson({
  required String id,
  required String titleEn,
  required String stockMode,
  String? stockQty,
  bool hasNewerGlobalVersion = false,
}) {
  return {
    'id': id,
    'seller_id': 'seller-1',
    'global_product_id': 'gp-1',
    'acknowledged_global_version': 1,
    'global_current_version': hasNewerGlobalVersion ? 2 : 1,
    'has_newer_global_version': hasNewerGlobalVersion,
    'seller_category_id': 'cat-1',
    'title_en': titleEn,
    'title_ur': 'ٹماٹر',
    'price_pkr': '120.00',
    'unit_type': 'kg',
    'stock_mode': stockMode,
    'stock_qty': stockQty,
    'seller_is_available': true,
    'effective_is_available': true,
    'moderation_status': 'APPROVED',
    'created_at': '2026-12-17T00:00:00Z',
    'updated_at': '2026-12-17T00:00:00Z',
  };
}

Map<String, dynamic> _orderSummaryJson(String id, String status) {
  return {
    'id': id,
    'order_number': 'SW-$id',
    'customer_id': 'cust-1',
    'customer_name': 'Usman',
    'order_status': status,
    'payment_status': 'COD_PENDING',
    'delivery_status': 'PENDING',
    'fulfilment_type': 'DELIVERY',
    'schedule_type': 'IMMEDIATE',
    'items_subtotal_pkr': '250.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '0.00',
    'total_cod_due_pkr': '300.00',
    'item_count': 1,
    'complaint_open': false,
    'phone_masked': false,
    'created_at': '2026-12-17T00:00:00Z',
    'updated_at': '2026-12-17T00:00:00Z',
  };
}

Map<String, dynamic> _orderDetailJson(String id, String status) {
  return {
    'id': id,
    'order_number': 'SW-$id',
    'customer_id': 'cust-1',
    'customer_name': 'Usman',
    'seller_id': 'seller-1',
    'city_id': 'city-1',
    'order_status': status,
    'payment_status': 'COD_PENDING',
    'delivery_status': 'PENDING',
    'fulfilment_type': 'DELIVERY',
    'schedule_type': 'IMMEDIATE',
    'unavailable_pref': 'ASK_ME_FIRST',
    'phone_masked': false,
    'items_subtotal_pkr': '250.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '0.00',
    'commission_rate_bps': 500,
    'commission_amount_pkr': '12.50',
    'total_cod_due_pkr': '300.00',
    'complaint_open': false,
    'created_at': '2026-12-17T00:00:00Z',
    'updated_at': '2026-12-17T00:00:00Z',
    'items': [
      {
        'id': 'item-1',
        'listing_id': 'listing-1',
        'snapshot_name_en': 'Onions',
        'snapshot_name_ur': 'پیاز',
        'snapshot_unit_type': 'kg',
        'snapshot_unit_price_pkr': '125.00',
        'original_quantity': '2.000',
        'original_line_total_pkr': '250.00',
        'active_quantity': '2.000',
        'active_line_total_pkr': '250.00',
        'line_status': 'ACTIVE',
      },
    ],
    'stock_movements': const [],
    'status_history': const [],
    'active_proposals': const [],
  };
}

void main() {
  group('Seller catalogue & orders widgets', () {
    testWidgets(
        'SellerCatalogueScreen renders NUMERICAL/TOGGLE listings, 409 dialog, and ack',
        (tester) async {
      final recorded = <http.Request>[];
      final harness = TestHarness(
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/seller/categories') {
            return _jsonResponse({
              'items': [
                {
                  'id': 'cat-1',
                  'seller_id': 'seller-1',
                  'name_en': 'Vegetables',
                  'name_ur': 'سبزیاں',
                  'display_order': 0,
                  'is_active': true,
                  'created_at': '2026-12-17T00:00:00Z',
                },
              ],
            });
          }
          if (request.url.path == '/api/v1/seller/listings' &&
              request.method == 'GET') {
            return _jsonResponse({
              'items': [
                _listingJson(
                  id: 'l-num',
                  titleEn: 'Tomatoes',
                  stockMode: 'NUMERICAL',
                  stockQty: '15.000',
                  hasNewerGlobalVersion: true,
                ),
                _listingJson(
                  id: 'l-tog',
                  titleEn: 'Coriander',
                  stockMode: 'TOGGLE',
                ),
              ],
            });
          }
          if (request.url.path == '/api/v1/seller/listings/l-num' &&
              request.method == 'PATCH') {
            return _jsonResponse(
              {
                'error': {
                  'code': 'UNRESOLVED_RESERVATIONS_EXIST',
                  'message': 'Unresolved reservations exist.',
                },
              },
              409,
            );
          }
          if (request.url.path ==
              '/api/v1/seller/listings/l-num/acknowledge-global-version') {
            return _jsonResponse(
              _listingJson(
                id: 'l-num',
                titleEn: 'Tomatoes',
                stockMode: 'NUMERICAL',
                stockQty: '15.000',
                hasNewerGlobalVersion: false,
              ),
            );
          }
          return _jsonResponse({});
        },
      );

      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        ChangeNotifierProvider<SellerState>.value(
          value: sellerState,
          child: const MaterialApp(
            localizationsDelegates: [
              AppLocalizations.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
            ],
            supportedLocales: [Locale('en'), Locale('ur')],
            home: Scaffold(body: SellerCatalogueScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Tomatoes'), findsOneWidget);
      expect(find.text('Coriander'), findsOneWidget);

      // Acknowledge global version.
      await tester.tap(find.byKey(const Key('ack_global_l-num')));
      await tester.pumpAndSettle();
      expect(
        recorded.any(
          (r) =>
              r.url.path ==
              '/api/v1/seller/listings/l-num/acknowledge-global-version',
        ),
        isTrue,
      );

      // Edit NUMERICAL listing -> triggers 409 UNRESOLVED_RESERVATIONS_EXIST dialog.
      await tester.tap(find.byKey(const Key('edit_listing_l-num')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('listing_dialog_save_btn')));
      await tester.pumpAndSettle();

      expect(
        find.byKey(const Key('unresolved_reservations_dialog')),
        findsOneWidget,
      );
    });

    testWidgets(
        'SellerOrdersScreen 5-tab queue + accept/reject/OP-05 + single-screen handover COD',
        (tester) async {
      String currentOrderStatus = 'PLACED';
      final recorded = <http.Request>[];

      final harness = TestHarness(
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/seller/orders') {
            final tab = request.url.queryParameters['tab'];
            if (tab == 'new') {
              return _jsonResponse({
                'items': [_orderSummaryJson('o-1', currentOrderStatus)],
              });
            }
            return _jsonResponse({'items': []});
          }
          if (request.url.path == '/api/v1/seller/orders/o-1') {
            return _jsonResponse(_orderDetailJson('o-1', currentOrderStatus));
          }
          if (request.url.path == '/api/v1/seller/orders/o-1/accept') {
            currentOrderStatus = 'ACCEPTED';
            return _jsonResponse(_orderDetailJson('o-1', 'ACCEPTED'));
          }
          if (request.url.path ==
              '/api/v1/seller/orders/o-1/start-preparing') {
            currentOrderStatus = 'PREPARING';
            return _jsonResponse(_orderDetailJson('o-1', 'PREPARING'));
          }
          if (request.url.path == '/api/v1/seller/orders/o-1/dispatch') {
            currentOrderStatus = 'OUT_FOR_DELIVERY';
            return _jsonResponse(_orderDetailJson('o-1', 'OUT_FOR_DELIVERY'));
          }
          if (request.url.path == '/api/v1/seller/orders/o-1/handover') {
            currentOrderStatus = 'HANDED_OVER';
            return _jsonResponse(_orderDetailJson('o-1', 'HANDED_OVER'));
          }
          return _jsonResponse({});
        },
      );

      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        ChangeNotifierProvider<SellerState>.value(
          value: sellerState,
          child: const MaterialApp(
            localizationsDelegates: [
              AppLocalizations.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
            ],
            supportedLocales: [Locale('en'), Locale('ur')],
            home: Scaffold(body: SellerOrdersScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Verify all 5 tabs exist.
      expect(find.byKey(const Key('seller_orders_tab_new')), findsOneWidget);
      expect(
        find.byKey(const Key('seller_orders_tab_preparing')),
        findsOneWidget,
      );
      expect(
        find.byKey(const Key('seller_orders_tab_dispatch_ready')),
        findsOneWidget,
      );
      expect(
        find.byKey(const Key('seller_orders_tab_completed')),
        findsOneWidget,
      );
      expect(
        find.byKey(const Key('seller_orders_tab_cancelled')),
        findsOneWidget,
      );

      // Open order detail.
      await tester.tap(find.byKey(const Key('seller_order_card_o-1')));
      await tester.pumpAndSettle();

      // PLACED -> Accept
      await tester.tap(find.byKey(const Key('order_accept_btn')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('accept_confirm_btn')));
      await tester.pumpAndSettle();

      // ACCEPTED -> Start Preparing
      await tester.tap(find.byKey(const Key('order_start_preparing_btn')));
      await tester.pumpAndSettle();

      // PREPARING -> Dispatch
      await tester.tap(find.byKey(const Key('order_dispatch_btn')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('dispatch_confirm_btn')));
      await tester.pumpAndSettle();

      // OUT_FOR_DELIVERY -> Single-screen Handover & COD check
      expect(find.byKey(const Key('handover_cod_card')), findsOneWidget);
      await tester.enterText(
        find.byKey(const Key('handover_collected_cash_field')),
        '280',
      );
      await tester.enterText(
        find.byKey(const Key('handover_discrepancy_note_field')),
        'Short Rs 20',
      );
      await tester.tap(find.byKey(const Key('handover_complete_btn')));
      await tester.pumpAndSettle();

      final handoverReq = recorded.firstWhere(
        (r) => r.url.path == '/api/v1/seller/orders/o-1/handover',
      );
      final body = jsonDecode(handoverReq.body) as Map<String, dynamic>;
      expect(body['cash_received'], isTrue);
      expect(body['collected_cash_pkr'], '280.00');
      expect(body['discrepancy_note'], 'Short Rs 20');
    });

    testWidgets('SellerOrderDetailScreen OP-05 unavailable items',
        (tester) async {
      final recorded = <http.Request>[];
      final harness = TestHarness(
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/seller/orders/o-2') {
            return _jsonResponse(_orderDetailJson('o-2', 'PLACED'));
          }
          if (request.url.path ==
              '/api/v1/seller/orders/o-2/unavailable-items') {
            return _jsonResponse(
              _orderDetailJson('o-2', 'AWAITING_CUSTOMER_ITEM_APPROVAL'),
            );
          }
          return _jsonResponse({});
        },
      );

      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        ChangeNotifierProvider<SellerState>.value(
          value: sellerState,
          child: const MaterialApp(
            localizationsDelegates: [
              AppLocalizations.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
            ],
            supportedLocales: [Locale('en'), Locale('ur')],
            home: SellerOrderDetailScreen(orderId: 'o-2'),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('order_unavailable_btn')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('unavailable_items_confirm_btn')));
      await tester.pumpAndSettle();

      expect(
        recorded.any(
          (r) => r.url.path == '/api/v1/seller/orders/o-2/unavailable-items',
        ),
        isTrue,
      );
    });

    testWidgets(
        'SellerOrderDetailScreen renders PREP_CANCEL_REQUESTED actions and error banner on 422',
        (tester) async {
      final recorded = <http.Request>[];
      final harness = TestHarness(
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/seller/orders/o-3') {
            return _jsonResponse(
              _orderDetailJson('o-3', 'PREP_CANCEL_REQUESTED'),
            );
          }
          if (request.url.path ==
              '/api/v1/seller/orders/o-3/prep-cancel/respond') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            if (body['decision'] == 'REJECT') {
              return _jsonResponse(
                {
                  'error': {
                    'code': 'VALIDATION_ERROR',
                    'message': 'Note required on reject.',
                  },
                },
                422,
              );
            }
            return _jsonResponse(
              _orderDetailJson('o-3', 'CANCELLED_BY_CUSTOMER'),
            );
          }
          return _jsonResponse({});
        },
      );

      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        ChangeNotifierProvider<SellerState>.value(
          value: sellerState,
          child: const MaterialApp(
            localizationsDelegates: [
              AppLocalizations.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
            ],
            supportedLocales: [Locale('en'), Locale('ur')],
            home: SellerOrderDetailScreen(orderId: 'o-3'),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('prep_cancel_accept_btn')), findsOneWidget);
      expect(find.byKey(const Key('prep_cancel_reject_btn')), findsOneWidget);

      await tester.tap(find.byKey(const Key('prep_cancel_reject_btn')));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('seller_order_error_banner')),
        findsOneWidget,
      );
      expect(find.text('Note required on reject.'), findsOneWidget);

      await tester.tap(find.byKey(const Key('prep_cancel_accept_btn')));
      await tester.pumpAndSettle();
      expect(
        recorded.any(
          (r) =>
              r.url.path == '/api/v1/seller/orders/o-3/prep-cancel/respond',
        ),
        isTrue,
      );
    });
  });
}
