import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/models/order.dart';
import 'package:sabzi_wala/models/seller.dart';
import 'package:sabzi_wala/screens/customer/checkout_screen.dart';
import 'package:sabzi_wala/screens/customer/shop_screen.dart';
import 'package:sabzi_wala/screens/profile_screen.dart';
import 'package:sabzi_wala/screens/seller_orders_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/services/local_cache_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/customer_state.dart';
import 'package:sabzi_wala/state/seller_state.dart';
import 'package:sabzi_wala/widgets/shimmer_skeletons.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'fakes.dart';

http.Response _jsonRes(Object data, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(data)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _cartJson({
  required double qty,
  String listingId = 'listing-1',
  String sellerId = 'seller-1',
  double unitPrice = 120.0,
  String fulfilmentType = 'DELIVERY',
}) {
  final subtotal = unitPrice * qty;
  const delivery = 40.0;
  return <String, dynamic>{
    'cart_id': 'cart-b1',
    'seller': {
      'id': sellerId,
      'shop_name_en': 'Green Sabzi',
      'shop_name_ur': 'گرین سبزی',
      'verification_status': 'VERIFIED_ACTIVE',
      'pickup_enabled': true,
      'delivery_enabled': true,
      'default_delivery_fee_pkr': delivery.toStringAsFixed(2),
      'min_order_amount_pkr': '100.00',
      'is_currently_open': true,
    },
    'fulfilment_type': fulfilmentType,
    'items': qty <= 0
        ? const <Map<String, dynamic>>[]
        : <Map<String, dynamic>>[
            {
              'listing_id': listingId,
              'title_en': 'Fresh Potato',
              'title_ur': 'تازہ آلو',
              'unit_type': 'kg',
              'unit_price_pkr': unitPrice.toStringAsFixed(2),
              'quantity': qty.toStringAsFixed(3),
              'line_total_pkr': subtotal.toStringAsFixed(2),
              'stock_mode': 'NUMERICAL',
              'stock_qty': '25.000',
              'effective_is_available': true,
              'is_quantity_available': true,
            },
          ],
    'items_subtotal_pkr': subtotal.toStringAsFixed(2),
    'delivery_fee_pkr': delivery.toStringAsFixed(2),
    'platform_fee_pkr': '0.00',
    'estimated_total_pkr': (subtotal + delivery).toStringAsFixed(2),
    'min_order_amount_pkr': '100.00',
    'meets_min_order': subtotal >= 100.0,
    'has_unavailable_items': false,
  };
}

Map<String, dynamic> _orderSummaryJson({
  String id = 'ord-1',
  String orderNumber = 'SW-2026-0101',
  String status = 'PLACED',
}) =>
    <String, dynamic>{
      'id': id,
      'order_number': orderNumber,
      'seller_id': 'seller-1',
      'shop_name_en': 'Green Sabzi',
      'shop_name_ur': 'گرین سبزی',
      'order_status': status,
      'payment_status': 'COD_PENDING',
      'delivery_status': 'PENDING',
      'fulfilment_type': 'DELIVERY',
      'schedule_type': 'IMMEDIATE',
      'items_subtotal_pkr': '240.00',
      'delivery_fee_pkr': '40.00',
      'platform_fee_pkr': '0.00',
      'total_cod_due_pkr': '280.00',
      'item_count': 1,
      'complaint_open': false,
      'phone_masked': true,
      'created_at': '2026-12-20T10:00:00Z',
      'updated_at': '2026-12-20T10:00:00Z',
    };

Map<String, dynamic> _sellerOrderSummaryJson({
  String id = 'sord-1',
  String orderNumber = 'SW-2026-0201',
  String status = 'PLACED',
}) =>
    <String, dynamic>{
      'id': id,
      'order_number': orderNumber,
      'customer_id': 'cust-1',
      'customer_name': 'Ali Khan',
      'order_status': status,
      'payment_status': 'COD_PENDING',
      'delivery_status': 'PENDING',
      'fulfilment_type': 'DELIVERY',
      'schedule_type': 'IMMEDIATE',
      'items_subtotal_pkr': '360.00',
      'delivery_fee_pkr': '40.00',
      'platform_fee_pkr': '0.00',
      'total_cod_due_pkr': '400.00',
      'item_count': 2,
      'complaint_open': false,
      'phone_masked': false,
      'created_at': '2026-12-20T10:00:00Z',
      'updated_at': '2026-12-20T10:00:00Z',
    };

void main() {
  group('1. Rapid Cart Tap Debounce & Monotonic Sequence', () {
    test(
      '6 rapid taps coalesce into 1 debounced server write and ignore stale out-of-order responses',
      () async {
        SharedPreferences.setMockInitialValues({});
        final putQuantities = <double>[];
        final firstPutStarted = Completer<void>();
        Completer<void>? slowFirstPutGate;
        var putCallCount = 0;

        final client = ApiClient(
          baseUrl: 'https://api.sabziwala.test',
          tokenProvider: () async => 'token-123',
          httpClient: MockClient((request) async {
            if (request.url.path == '/api/v1/cart' && request.method == 'GET') {
              return _jsonRes(_cartJson(qty: 1));
            }
            if (request.url.path == '/api/v1/cart/items' &&
                request.method == 'PUT') {
              putCallCount++;
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              final qty = double.parse(body['quantity'].toString());
              putQuantities.add(qty);
              if (putCallCount == 1 && !firstPutStarted.isCompleted) {
                firstPutStarted.complete();
              }
              if (putCallCount == 1 && slowFirstPutGate != null) {
                await slowFirstPutGate.future;
              }
              return _jsonRes(_cartJson(qty: qty));
            }
            return _jsonRes({});
          }),
        );

        final state = CustomerState(
          apiClient: client,
          isAuthenticated: true,
          cartDebounceDuration: const Duration(milliseconds: 20),
        );
        await state.loadCart();
        expect(state.quantityInCart('listing-1'), 1.0);

        // 6 rapid taps: 2 -> 3 -> 4 -> 5 -> 6 -> 7
        final futures = <Future<void>>[
          state.updateCartItemQuantity('listing-1', 2.0),
          state.updateCartItemQuantity('listing-1', 3.0),
          state.updateCartItemQuantity('listing-1', 4.0),
          state.updateCartItemQuantity('listing-1', 5.0),
          state.updateCartItemQuantity('listing-1', 6.0),
          state.updateCartItemQuantity('listing-1', 7.0),
        ];

        // UI updates instantaneously to 7 before any server write fires
        expect(state.quantityInCart('listing-1'), 7.0);
        expect(putQuantities, isEmpty);

        // Hold the first debounced request in-flight, then trigger a newer tap (qty 9)
        slowFirstPutGate = Completer<void>();
        await firstPutStarted.future;
        expect(putQuantities, [7.0]);

        // Newer tap while qty=7 request is still in-flight
        final newerFuture = state.updateCartItemQuantity('listing-1', 9.0);
        expect(state.quantityInCart('listing-1'), 9.0);
        await newerFuture;
        expect(putQuantities, [7.0, 9.0]);
        expect(state.quantityInCart('listing-1'), 9.0);

        // Now complete the stale qty=7 response -> must be ignored!
        slowFirstPutGate.complete();
        await Future.wait(futures);
        expect(state.quantityInCart('listing-1'), 9.0);
        state.dispose();
      },
    );
  });

  group('2. ShopScreen Inline Stepper (Add -> Inc -> Dec to 0)', () {
    testWidgets(
      'shows Add button at qty 0, switches to inline stepper on add, increments, and removes at 0',
      (tester) async {
        SharedPreferences.setMockInitialValues({});
        double serverQty = 0;

        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              return _jsonRes(buildAuthMeJson());
            }
            if (request.url.path == '/api/v1/discovery/shops/seller-1') {
              return _jsonRes({
                'id': 'seller-1',
                'shop_name_en': 'Green Sabzi',
                'shop_name_ur': 'گرین سبزی',
                'is_currently_open': true,
                'effective_delivery_fee_pkr': '40.00',
                'seller_categories': [],
              });
            }
            if (request.url.path == '/api/v1/discovery/shops/seller-1/listings') {
              return _jsonRes({
                'items': [
                  {
                    'id': 'listing-1',
                    'seller_id': 'seller-1',
                    'title_en': 'Fresh Potato',
                    'title_ur': 'تازہ آلو',
                    'unit_type': 'kg',
                    'price_pkr': '120.00',
                    'stock_mode': 'NUMERICAL',
                    'stock_qty': '25.000',
                    'effective_is_available': true,
                  },
                ],
              });
            }
            if (request.url.path == '/api/v1/discovery/shops/seller-1/reviews') {
              return _jsonRes({'items': [], 'total': 0});
            }
            if (request.url.path == '/api/v1/cart/items' &&
                request.method == 'PUT') {
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              serverQty = double.parse(body['quantity'].toString());
              return _jsonRes(_cartJson(qty: serverQty));
            }
            if (request.url.path == '/api/v1/cart/items/listing-1' &&
                request.method == 'DELETE') {
              serverQty = 0;
              return _jsonRes({'items': []});
            }
            return _jsonRes({});
          },
        );
        await harness.appState.bootstrap();
        final customerState = CustomerState(
          apiClient: harness.appState.apiClient,
          isAuthenticated: true,
          cartDebounceDuration: const Duration(milliseconds: 20),
        );

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AppState>.value(value: harness.appState),
              ChangeNotifierProvider<CustomerState>.value(value: customerState),
            ],
            child: const MaterialApp(
              localizationsDelegates: [
                AppLocalizations.delegate,
                GlobalMaterialLocalizations.delegate,
                GlobalWidgetsLocalizations.delegate,
                GlobalCupertinoLocalizations.delegate,
              ],
              supportedLocales: [Locale('en'), Locale('ur')],
              home: ShopScreen(sellerId: 'seller-1'),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Initially qty == 0 -> Add button visible, stepper absent
        expect(find.byKey(const Key('add_to_cart_listing-1')), findsOneWidget);
        expect(find.byKey(const Key('stepper_inc_listing-1')), findsNothing);

        // Tap Add -> switches to inline stepper with qty 1
        await tester.tap(find.byKey(const Key('add_to_cart_listing-1')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('add_to_cart_listing-1')), findsNothing);
        expect(find.byKey(const Key('stepper_inc_listing-1')), findsOneWidget);
        expect(find.byKey(const Key('stepper_dec_listing-1')), findsOneWidget);
        expect(customerState.quantityInCart('listing-1'), 1.0);

        // Tap + -> qty 2
        await tester.tap(find.byKey(const Key('stepper_inc_listing-1')));
        await tester.pump(const Duration(milliseconds: 50));
        await tester.pumpAndSettle();
        expect(customerState.quantityInCart('listing-1'), 2.0);
        expect(serverQty, 2.0);

        // Tap - twice -> qty 1 -> qty 0 (removed, Add button restored)
        await tester.tap(find.byKey(const Key('stepper_dec_listing-1')));
        await tester.pump(const Duration(milliseconds: 50));
        await tester.pumpAndSettle();
        expect(customerState.quantityInCart('listing-1'), 1.0);

        await tester.tap(find.byKey(const Key('stepper_dec_listing-1')));
        await tester.pumpAndSettle();
        expect(customerState.quantityInCart('listing-1'), 0.0);
        expect(serverQty, 0.0);
        expect(find.byKey(const Key('add_to_cart_listing-1')), findsOneWidget);
        customerState.dispose();
      },
    );
  });

  group('3. IndexedStack, No-Wipe Orders Refresh & High-Contrast TabBar', () {
    testWidgets(
      'CustomerShell uses IndexedStack; OrdersScreen & SellerOrdersScreen wrap TabBar in high-contrast Material and never wipe loaded orders on refresh',
      (tester) async {
        SharedPreferences.setMockInitialValues({});
        Completer<void>? secondOrdersGate;
        var ordersRequests = 0;

        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              return _jsonRes(buildAuthMeJson());
            }
            if (request.url.path == '/api/v1/discovery/cities') {
              return _jsonRes([
                {
                  'id': 'city-1',
                  'name_en': 'Faisalabad',
                  'name_ur': 'فیصل آباد',
                  'center_lat': 31.45,
                  'center_lng': 73.13,
                },
              ]);
            }
            if (request.url.path.endsWith('/areas')) {
              return _jsonRes([
                {
                  'id': 'area-1',
                  'city_id': 'city-1',
                  'name_en': 'Peoples Colony',
                  'name_ur': 'پیپلز کالونی',
                  'centroid_lat': 31.41,
                  'centroid_lng': 73.11,
                },
              ]);
            }
            if (request.url.path == '/api/v1/discovery/shops') {
              return _jsonRes({'items': []});
            }
            if (request.url.path == '/api/v1/cart') {
              return _jsonRes({'items': []});
            }
            if (request.url.path == '/api/v1/orders') {
              ordersRequests++;
              if (ordersRequests > 2 && secondOrdersGate != null) {
                await secondOrdersGate.future;
              }
              final group = request.url.queryParameters['status_group'];
              if (group == 'active') {
                return _jsonRes({'items': [_orderSummaryJson()]});
              }
              return _jsonRes({'items': []});
            }
            if (request.url.path == '/api/v1/seller/orders') {
              return _jsonRes({'items': [_sellerOrderSummaryJson()]});
            }
            if (request.url.path == '/api/v1/notifications') {
              return _jsonRes({'items': [], 'unread_count': 0});
            }
            return _jsonRes({});
          },
        );
        await harness.appState.bootstrap();
        final customerState = CustomerState(
          apiClient: harness.appState.apiClient,
          isAuthenticated: true,
        );
        final sellerState = SellerState(
          apiClient: harness.appState.apiClient,
          isAuthenticated: true,
        );

        await tester.pumpWidget(
          SabziWalaApp(
            appState: harness.appState,
            customerState: customerState,
            sellerState: sellerState,
          ),
        );
        await tester.pumpAndSettle();

        // CustomerShell uses IndexedStack so all 3 tabs stay mounted
        expect(find.byKey(const Key('customer_indexed_stack')), findsOneWidget);

        // Switch to Orders tab
        await tester.tap(find.byKey(const Key('nav_orders')));
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('orders_tabbar_surface')), findsOneWidget);
        final ordersSurface = tester.widget<Material>(
          find.byKey(const Key('orders_tabbar_surface')),
        );
        expect(ordersSurface.color, isNotNull);
        expect(find.byKey(const Key('order_card_ord-1')), findsOneWidget);

        // Trigger refresh while orders are already loaded -> no shimmer wipe!
        secondOrdersGate = Completer<void>();
        final refreshFuture = customerState.loadOrders();
        await tester.pump();
        expect(find.byType(OrderCardSkeleton), findsNothing);
        expect(find.byKey(const Key('order_card_ord-1')), findsOneWidget);
        secondOrdersGate.complete();
        await refreshFuture;
        await tester.pumpAndSettle();

        // Verify SellerOrdersScreen TabBar surface too
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AppState>.value(value: harness.appState),
              ChangeNotifierProvider<SellerState>.value(value: sellerState),
            ],
            child: MaterialApp(
              theme: ThemeData(
                appBarTheme: const AppBarTheme(
                  backgroundColor: Color(0xFF1B5E20),
                ),
              ),
              localizationsDelegates: const [
                AppLocalizations.delegate,
                GlobalMaterialLocalizations.delegate,
                GlobalWidgetsLocalizations.delegate,
                GlobalCupertinoLocalizations.delegate,
              ],
              supportedLocales: const [Locale('en'), Locale('ur')],
              home: const Scaffold(body: SellerOrdersScreen(isActive: false)),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.byKey(const Key('seller_orders_tabbar_surface')),
          findsOneWidget,
        );
        final sellerSurface = tester.widget<Material>(
          find.byKey(const Key('seller_orders_tabbar_surface')),
        );
        expect(sellerSurface.color, const Color(0xFF1B5E20));

        customerState.dispose();
        sellerState.dispose();
      },
    );
  });

  group('4. LocalCacheService User Caches Round-Trip & Clear', () {
    test(
      'round-trips customer orders, seller orders, seller catalogue and clears on sign-out',
      () async {
        SharedPreferences.setMockInitialValues({});
        const cache = LocalCacheService();

        final activeOrder = OrderSummary.fromJson(_orderSummaryJson());
        final historyOrder = OrderSummary.fromJson(
          _orderSummaryJson(
            id: 'ord-2',
            orderNumber: 'SW-2026-0102',
            status: 'COMPLETED',
          ),
        );
        await cache.saveCustomerOrders(
          active: [activeOrder],
          history: [historyOrder],
        );
        final loadedCust = await cache.loadCustomerOrders();
        expect(loadedCust, isNotNull);
        expect(loadedCust!.active.single.orderNumber, 'SW-2026-0101');
        expect(loadedCust.history.single.orderNumber, 'SW-2026-0102');

        final sellerOrder =
            SellerOrderSummary.fromJson(_sellerOrderSummaryJson());
        await cache.saveSellerOrders(SellerOrderTab.newOrders, [sellerOrder]);
        final loadedSellerOrders =
            await cache.loadSellerOrders(SellerOrderTab.newOrders);
        expect(loadedSellerOrders, isNotNull);
        expect(loadedSellerOrders!.single.orderNumber, 'SW-2026-0201');

        final category = SellerCategory.fromJson({
          'id': 'cat-1',
          'seller_id': 'seller-1',
          'name_en': 'Vegetables',
          'name_ur': 'سبزیاں',
          'display_order': 1,
          'is_active': true,
          'created_at': '2026-12-20T10:00:00Z',
        });
        final listing = SellerListing.fromJson({
          'id': 'list-1',
          'seller_id': 'seller-1',
          'seller_category_id': 'cat-1',
          'title_en': 'Tomato',
          'title_ur': 'ٹماٹر',
          'price_pkr': '150.00',
          'unit_type': 'kg',
          'stock_mode': 'NUMERICAL',
          'stock_qty': '12.000',
          'seller_is_available': true,
          'effective_is_available': true,
          'moderation_status': 'ACTIVE',
          'created_at': '2026-12-20T10:00:00Z',
          'updated_at': '2026-12-20T10:00:00Z',
        });
        await cache.saveSellerCatalogue(
          categories: [category],
          listings: [listing],
        );
        final loadedCat = await cache.loadSellerCatalogue();
        expect(loadedCat, isNotNull);
        expect(loadedCat!.categories.single.nameEn, 'Vegetables');
        expect(loadedCat.listings.single.titleEn, 'Tomato');

        await cache.clearUserCaches();
        expect(await cache.loadCustomerOrders(), isNull);
        expect(await cache.loadSellerOrders(SellerOrderTab.newOrders), isNull);
        expect(await cache.loadSellerCatalogue(), isNull);
      },
    );
  });

  group('5. ProfileScreen COD Trust Card & Checkout Pre-Confirm Dialog', () {
    testWidgets(
      'ProfileScreen renders COD Trust & Limit card with tier, completed orders, strikes and limit',
      (tester) async {
        SharedPreferences.setMockInitialValues({});
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              final me = buildAuthMeJson();
              me['cod_trust'] = {
                'tier': 'TRUSTED',
                'completed_orders': 6,
                'verified_refusals_30d': 1,
                'max_cod_pkr': '10000.00',
              };
              return _jsonRes(me);
            }
            if (request.url.path == '/api/v1/account/addresses') {
              return _jsonRes({'items': []});
            }
            return _jsonRes({});
          },
        );
        await harness.appState.bootstrap();
        final customerState = CustomerState(
          apiClient: harness.appState.apiClient,
          isAuthenticated: true,
        );

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AppState>.value(value: harness.appState),
              ChangeNotifierProvider<CustomerState>.value(value: customerState),
            ],
            child: const MaterialApp(
              localizationsDelegates: [
                AppLocalizations.delegate,
                GlobalMaterialLocalizations.delegate,
                GlobalWidgetsLocalizations.delegate,
                GlobalCupertinoLocalizations.delegate,
              ],
              supportedLocales: [Locale('en'), Locale('ur')],
              home: ProfileScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.scrollUntilVisible(
          find.byKey(const Key('profile_cod_trust_card')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.byKey(const Key('profile_cod_trust_card')), findsOneWidget);
        expect(find.text('Trusted'), findsOneWidget);
        expect(find.text('6'), findsOneWidget);
        expect(find.text('1 / 3'), findsOneWidget);
        expect(find.text('Rs 10000'), findsOneWidget);
        customerState.dispose();
      },
    );

    testWidgets(
      'CheckoutScreen shows under-cap COD limit pill and requires confirming bilingual fair-use dialog',
      (tester) async {
        SharedPreferences.setMockInitialValues({});
        var createOrderCalls = 0;

        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              final me = buildAuthMeJson();
              me['cod_trust'] = {
                'tier': 'NEW',
                'completed_orders': 0,
                'verified_refusals_30d': 0,
                'max_cod_pkr': '2000.00',
              };
              return _jsonRes(me);
            }
            if (request.url.path == '/api/v1/cart') {
              return _jsonRes(_cartJson(qty: 2, unitPrice: 120.0));
            }
            if (request.url.path == '/api/v1/account/addresses') {
              return _jsonRes({
                'items': [
                  {
                    'id': 'addr-1',
                    'city_id': 'city-1',
                    'area_id': 'area-1',
                    'label': 'Home',
                    'street_address': 'House 12',
                    'lat': 31.41,
                    'lng': 73.11,
                    'is_default': true,
                  },
                ],
              });
            }
            if (request.url.path == '/api/v1/orders' &&
                request.method == 'POST') {
              createOrderCalls++;
              return _jsonRes({
                'id': 'ord-new-1',
                'order_number': 'SW-2026-0999',
                'customer_id': 'user-1',
                'seller_id': 'seller-1',
                'city_id': 'city-1',
                'shop_name_en': 'Green Sabzi',
                'shop_name_ur': 'گرین سبزی',
                'order_status': 'PLACED',
                'payment_status': 'COD_PENDING',
                'delivery_status': 'PENDING',
                'fulfilment_type': 'DELIVERY',
                'schedule_type': 'IMMEDIATE',
                'unavailable_pref': 'ASK_ME_FIRST',
                'phone_masked': true,
                'items_subtotal_pkr': '240.00',
                'delivery_fee_pkr': '40.00',
                'platform_fee_pkr': '0.00',
                'total_cod_due_pkr': '280.00',
                'complaint_open': false,
                'can_review': false,
                'created_at': '2026-12-20T10:00:00Z',
                'updated_at': '2026-12-20T10:00:00Z',
                'items': [],
                'status_history': [],
                'active_proposals': [],
              });
            }
            if (request.url.path == '/api/v1/orders') {
              return _jsonRes({'items': []});
            }
            if (request.url.path == '/api/v1/orders/ord-new-1') {
              return _jsonRes({
                'id': 'ord-new-1',
                'order_number': 'SW-2026-0999',
                'customer_id': 'user-1',
                'seller_id': 'seller-1',
                'city_id': 'city-1',
                'shop_name_en': 'Green Sabzi',
                'shop_name_ur': 'گرین سبزی',
                'order_status': 'PLACED',
                'payment_status': 'COD_PENDING',
                'delivery_status': 'PENDING',
                'fulfilment_type': 'DELIVERY',
                'schedule_type': 'IMMEDIATE',
                'unavailable_pref': 'ASK_ME_FIRST',
                'phone_masked': true,
                'items_subtotal_pkr': '240.00',
                'delivery_fee_pkr': '40.00',
                'platform_fee_pkr': '0.00',
                'total_cod_due_pkr': '280.00',
                'complaint_open': false,
                'can_review': false,
                'created_at': '2026-12-20T10:00:00Z',
                'updated_at': '2026-12-20T10:00:00Z',
                'items': [],
                'status_history': [],
                'active_proposals': [],
              });
            }
            return _jsonRes({});
          },
        );
        await harness.appState.bootstrap();
        final customerState = CustomerState(
          apiClient: harness.appState.apiClient,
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

        // Under-cap COD limit pill is visible (no cap exceeded banner)
        expect(find.byKey(const Key('cod_cap_exceeded_banner')), findsNothing);
        await tester.scrollUntilVisible(
          find.byKey(const Key('cod_limit_pill')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.byKey(const Key('cod_limit_pill')), findsOneWidget);
        expect(find.text('COD Limit: Rs 2000'), findsOneWidget);

        // Tap Place Order -> dialog appears with EN + UR fair-use policy
        await tester.scrollUntilVisible(
          find.byKey(const Key('place_order_button')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.tap(find.byKey(const Key('place_order_button')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('cod_confirm_dialog')), findsOneWidget);
        expect(find.textContaining('2 strikes = Pickup Only'), findsOneWidget);
        expect(find.textContaining('2 اسٹرائیکس = صرف پک اپ'), findsOneWidget);

        // Cancel dialog -> does NOT place order
        await tester.tap(find.byKey(const Key('cod_confirm_cancel_button')));
        await tester.pumpAndSettle();
        expect(createOrderCalls, 0);

        // Tap Place Order again -> Confirm -> places order
        await tester.tap(find.byKey(const Key('place_order_button')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('cod_confirm_submit_button')));
        await tester.pumpAndSettle();
        expect(createOrderCalls, 1);
        customerState.dispose();
      },
    );
  });
}
