import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:provider/provider.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/screens/customer/checkout_screen.dart';
import 'package:sabzi_wala/screens/seller_order_detail_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/customer_state.dart';
import 'package:sabzi_wala/state/seller_state.dart';

import 'fakes.dart';

http.Response _jsonRes(Object data, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(data)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _cartJson({
  String fulfilmentType = 'DELIVERY',
  String subtotal = '1800.00',
  String? deliveryFee = '50.00',
  String total = '1850.00',
}) {
  return <String, dynamic>{
    'cart_id': 'cart-m2',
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
    'fulfilment_type': fulfilmentType,
    'items': [
      {
        'listing_id': 'list-1',
        'title_en': 'Potatoes',
        'title_ur': 'آلو',
        'unit_type': 'kg',
        'unit_price_pkr': '900.00',
        'quantity': '2.000',
        'line_total_pkr': subtotal,
        'stock_mode': 'NUMERICAL',
        'stock_qty': '20.000',
        'effective_is_available': true,
        'is_quantity_available': true,
      },
    ],
    'items_subtotal_pkr': subtotal,
    'delivery_fee_pkr': deliveryFee,
    'platform_fee_pkr': '0.00',
    'estimated_total_pkr': total,
    'meets_minimum_order': true,
    'minimum_order_shortfall_pkr': '0.00',
    'updated_at': '2026-12-09T07:00:00Z',
  };
}

Map<String, dynamic> _sellerOrderDetailJson({
  required Map<String, dynamic> buyerTrust,
}) {
  return <String, dynamic>{
    'id': 'ord-m2-1',
    'order_number': 'SW-20261209-M201',
    'customer_id': 'cust-1',
    'customer_name': 'Ali Buyer',
    'buyer_trust': buyerTrust,
    'seller_id': 'seller-1',
    'city_id': 'city-1',
    'order_status': 'PLACED',
    'payment_status': 'COD_PENDING',
    'delivery_status': 'NOT_STARTED',
    'fulfilment_type': 'DELIVERY',
    'schedule_type': 'IMMEDIATE',
    'unavailable_pref': 'ASK_ME_FIRST',
    'contact_phone': '+923001234567',
    'phone_masked': false,
    'items_subtotal_pkr': '500.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '0.00',
    'commission_rate_bps': 0,
    'commission_amount_pkr': '0.00',
    'total_cod_due_pkr': '550.00',
    'complaint_open': false,
    'created_at': '2026-12-09T07:00:00Z',
    'updated_at': '2026-12-09T07:00:00Z',
    'items': const [],
    'stock_movements': const [],
    'status_history': const [],
    'active_proposals': const [],
  };
}

void main() {
  group('Milestone 2: Smart COD Trust Mobile UI', () {
    testWidgets(
      'CheckoutScreen shows Pickup-Only banner, disables Place Order, switches to Pickup on tap, and shows COD cap warning',
      (tester) async {
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              return _jsonRes({
                ...buildAuthMeJson(),
                'cod_trust': {
                  'tier': 'PICKUP_ONLY',
                  'completed_orders': 1,
                  'verified_refusals_30d': 2,
                  'max_cod_pkr': '1500.00',
                },
              });
            }
            if (request.url.path == '/api/v1/cart') {
              return _jsonRes(_cartJson(
                fulfilmentType: 'DELIVERY',
                subtotal: '1800.00',
                deliveryFee: '50.00',
                total: '1850.00',
              ));
            }
            if (request.url.path == '/api/v1/cart/items' &&
                request.method == 'PUT') {
              return _jsonRes(_cartJson(
                fulfilmentType: 'PICKUP',
                subtotal: '1800.00',
                deliveryFee: null,
                total: '1800.00',
              ));
            }
            if (request.url.path == '/api/v1/users/me/addresses') {
              return _jsonRes({'items': const []});
            }
            return _jsonRes({});
          },
        );

        await harness.appState.bootstrap();
        final customerState = CustomerState(
          apiClient: harness.apiClient,
          isAuthenticated: true,
        );
        await customerState.loadCart();

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AppState>.value(value: harness.appState),
              ChangeNotifierProvider<CustomerState>.value(value: customerState),
            ],
            child: const MaterialApp(
              locale: Locale('en'),
              localizationsDelegates: [
                AppLocalizations.delegate,
                GlobalMaterialLocalizations.delegate,
                GlobalWidgetsLocalizations.delegate,
                GlobalCupertinoLocalizations.delegate,
              ],
              supportedLocales: [Locale('en'), Locale('ur')],
              home: CheckoutScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Pickup-Only banner & COD cap warning both visible
        expect(find.byKey(const Key('cod_pickup_only_banner')), findsOneWidget);
        expect(find.text('Pickup Only Account'), findsOneWidget);
        expect(find.byKey(const Key('cod_cap_exceeded_banner')), findsOneWidget);
        expect(find.text('COD Limit Exceeded'), findsOneWidget);

        // Place Order button is disabled while in DELIVERY
        await tester.scrollUntilVisible(
          find.byKey(const Key('place_order_button')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        final placeBtnBefore = tester.widget<FilledButton>(
          find.byKey(const Key('place_order_button')),
        );
        expect(placeBtnBefore.onPressed, isNull);

        // Scroll back up and tap one-tap "Switch to Pickup"
        await tester.scrollUntilVisible(
          find.byKey(const Key('switch_to_pickup_button')),
          -200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.tap(find.byKey(const Key('switch_to_pickup_button')));
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('cod_pickup_only_banner')), findsNothing);
        expect(customerState.fulfilmentType, 'PICKUP');
        expect(customerState.serverCart?.fulfilmentType, 'PICKUP');

        // Place Order button is now enabled
        await tester.scrollUntilVisible(
          find.byKey(const Key('place_order_button')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        final placeBtnAfter = tester.widget<FilledButton>(
          find.byKey(const Key('place_order_button')),
        );
        expect(placeBtnAfter.onPressed, isNotNull);
      },
    );

    testWidgets(
      'SellerOrderDetailScreen renders Buyer Trust badge in EN and UR',
      (tester) async {
        Future<void> verifyBadge({
          required Map<String, dynamic> trustJson,
          required Locale locale,
          required String expectedText,
        }) async {
          final harness = TestHarness(
            initialSession: const AuthSessionInfo(accessToken: 'jwt-seller'),
            handler: (request) async {
              if (request.url.path == '/api/v1/seller/orders/ord-m2-1') {
                return _jsonRes(_sellerOrderDetailJson(buyerTrust: trustJson));
              }
              return _jsonRes({});
            },
          );
          final sellerState = SellerState(
            apiClient: harness.apiClient,
            isAuthenticated: true,
          );

          await tester.pumpWidget(const SizedBox.shrink());
          await tester.pumpWidget(
            ChangeNotifierProvider<SellerState>.value(
              value: sellerState,
              child: MaterialApp(
                locale: locale,
                localizationsDelegates: const [
                  AppLocalizations.delegate,
                  GlobalMaterialLocalizations.delegate,
                  GlobalWidgetsLocalizations.delegate,
                  GlobalCupertinoLocalizations.delegate,
                ],
                supportedLocales: const [Locale('en'), Locale('ur')],
                home: const SellerOrderDetailScreen(orderId: 'ord-m2-1'),
              ),
            ),
          );
          await tester.pumpAndSettle();

          expect(find.byKey(const Key('buyer_trust_badge')), findsOneWidget);
          expect(find.text(expectedText), findsOneWidget);
        }

        await verifyBadge(
          trustJson: {
            'tier': 'TRUSTED',
            'completed_orders': 5,
            'verified_refusals_30d': 0,
            'max_cod_pkr': '10000.00',
          },
          locale: const Locale('en'),
          expectedText: 'Trusted Buyer • 5 orders',
        );

        await verifyBadge(
          trustJson: {
            'tier': 'NEW',
            'completed_orders': 0,
            'verified_refusals_30d': 0,
            'max_cod_pkr': '2000.00',
          },
          locale: const Locale('ur'),
          expectedText: 'نیا خریدار — تصدیق کے لیے کال کریں',
        );

        await verifyBadge(
          trustJson: {
            'tier': 'WATCHLIST',
            'completed_orders': 3,
            'verified_refusals_30d': 1,
            'max_cod_pkr': '1500.00',
          },
          locale: const Locale('en'),
          expectedText: '1 recent refusal(s)',
        );

        await verifyBadge(
          trustJson: {
            'tier': 'PICKUP_ONLY',
            'completed_orders': 0,
            'verified_refusals_30d': 2,
            'max_cod_pkr': '1500.00',
          },
          locale: const Locale('ur'),
          expectedText: 'صرف پک اپ خریدار',
        );
      },
    );
  });
}
