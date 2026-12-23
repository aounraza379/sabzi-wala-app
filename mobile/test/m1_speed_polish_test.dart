import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/models/discovery.dart';
import 'package:sabzi_wala/screens/customer/cart_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/services/local_cache_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/customer_state.dart';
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
  String sellerId = 'seller-1',
  String listingId = 'listing-1',
}) {
  final lineTotal = 120.0 * qty;
  return {
    'cart_id': 'cart-1',
    'seller': {
      'id': sellerId,
      'shop_name_en': 'Ali Sabzi',
      'shop_name_ur': 'علی سبزی',
      'verification_status': 'VERIFIED_ACTIVE',
      'pickup_enabled': true,
      'delivery_enabled': true,
      'default_delivery_fee_pkr': '50.00',
      'min_order_amount_pkr': '100.00',
      'is_currently_open': true,
    },
    'fulfilment_type': 'DELIVERY',
    'items': [
      {
        'listing_id': listingId,
        'title_en': 'Fresh Potato',
        'title_ur': 'تازہ آلو',
        'unit_type': 'kg',
        'unit_price_pkr': '120.00',
        'quantity': qty.toStringAsFixed(3),
        'line_total_pkr': lineTotal.toStringAsFixed(2),
        'stock_mode': 'NUMERICAL',
        'stock_qty': '10.000',
        'effective_is_available': true,
        'is_quantity_available': true,
      },
    ],
    'items_subtotal_pkr': lineTotal.toStringAsFixed(2),
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '10.00',
    'estimated_total_pkr': (lineTotal + 60.0).toStringAsFixed(2),
    'min_order_amount_pkr': '100.00',
    'meets_min_order': lineTotal >= 100.0,
    'has_unavailable_items': false,
  };
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('LocalCacheService & Stale-While-Revalidate Discovery', () {
    test('hydrates cached shops immediately without spinner then refreshes silently',
        () async {
      SharedPreferences.setMockInitialValues({});
      const cache = LocalCacheService();

      await cache.saveCities(const [
        City(
          id: 'city-1',
          slug: 'faisalabad',
          nameEn: 'Faisalabad',
          nameUr: 'فیصل آباد',
          timezone: 'Asia/Karachi',
          centerLat: 31.45,
          centerLng: 73.13,
        ),
      ]);
      await cache.saveAreas('city-1', const [
        Area(
          id: 'area-1',
          cityId: 'city-1',
          nameEn: 'D-Ground',
          nameUr: 'ڈی گراؤنڈ',
          centroidLat: 31.41,
          centroidLng: 73.11,
        ),
      ]);
      await cache.saveShops(
        cityId: 'city-1',
        areaId: 'area-1',
        fulfilmentType: 'DELIVERY',
        cityWide: false,
        shops: const [
          ShopSummary(
            sellerId: 'seller-cached',
            cityId: 'city-1',
            areaId: 'area-1',
            shopNameEn: 'Cached Sabzi',
            shopNameUr: 'کیشڈ سبزی',
            lat: 31.41,
            lng: 73.11,
            distanceKm: 0.4,
            isCurrentlyOpen: true,
            pickupEnabled: true,
            deliveryEnabled: true,
            deliveryFeePkr: 40,
            ratingCount: 3,
            avgRating: 4.7,
          ),
        ],
      );

      final apiGate = Completer<void>();
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => null,
        httpClient: MockClient((request) async {
          await apiGate.future;
          if (request.url.path == '/api/v1/cities') {
            return _jsonRes({
              'items': [
                {
                  'id': 'city-1',
                  'slug': 'faisalabad',
                  'name_en': 'Faisalabad',
                  'name_ur': 'فیصل آباد',
                  'timezone': 'Asia/Karachi',
                  'center_lat': 31.45,
                  'center_lng': 73.13,
                },
              ],
            });
          }
          if (request.url.path == '/api/v1/cities/city-1/areas') {
            return _jsonRes({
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
          if (request.url.path == '/api/v1/discovery/shops') {
            return _jsonRes({
              'items': [
                {
                  'seller_id': 'seller-fresh',
                  'city_id': 'city-1',
                  'area_id': 'area-1',
                  'shop_name_en': 'Fresh Sabzi',
                  'shop_name_ur': 'تازہ سبزی',
                  'lat': 31.41,
                  'lng': 73.11,
                  'distance_km': 0.2,
                  'is_currently_open': true,
                  'pickup_enabled': true,
                  'delivery_enabled': true,
                  'delivery_fee_pkr': '30.00',
                  'rating_count': 5,
                  'avg_rating': 4.9,
                },
              ],
              'total': 1,
              'limit': 20,
              'offset': 0,
              'has_more': false,
            });
          }
          return _jsonRes({});
        }),
      );

      final state = CustomerState(
        apiClient: client,
        cacheService: cache,
      );

      var sawLoadingTrue = false;
      state.addListener(() {
        if (state.isLoadingShops) sawLoadingTrue = true;
      });

      final future = state.initDiscovery();
      // Allow cache microtasks to run while API is still blocked on apiGate.
      await pumpEventQueue();

      expect(state.shops.length, 1);
      expect(state.shops.first.shopNameEn, 'Cached Sabzi');
      expect(sawLoadingTrue, isFalse);

      // Now let the live API respond and verify silent refresh + cache writeback.
      apiGate.complete();
      await future;

      expect(state.shops.length, 1);
      expect(state.shops.first.shopNameEn, 'Fresh Sabzi');
      final persisted = await cache.loadShops(
        cityId: 'city-1',
        areaId: 'area-1',
        fulfilmentType: 'DELIVERY',
        cityWide: false,
      );
      expect(persisted?.first.shopNameEn, 'Fresh Sabzi');
    });

    test('corrupt cache entries fail silently to null', () async {
      SharedPreferences.setMockInitialValues({
        'sw_cache_cities_v1': '{not-valid-json',
        LocalCacheService.areasCacheKey('city-1'): '{"items": "bad-type"}',
        LocalCacheService.shopsCacheKey(
          cityId: 'city-1',
          areaId: 'area-1',
          fulfilmentType: 'DELIVERY',
          cityWide: false,
        ): '[]',
      });
      const cache = LocalCacheService();

      expect(await cache.loadCities(), isNull);
      expect(await cache.loadAreas('city-1'), isNull);
      expect(
        await cache.loadShops(
          cityId: 'city-1',
          areaId: 'area-1',
          fulfilmentType: 'DELIVERY',
          cityWide: false,
        ),
        isNull,
      );
    });
  });

  group('Optimistic Cart Mutations & Rollback', () {
    test('updateCartItemQuantity and removeCartItem mutate immediately without spinner and rollback on ApiError',
        () async {
      SharedPreferences.setMockInitialValues({});
      var failNextPatch = false;
      Completer<void>? patchGate;

      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'token-123',
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/cart' && request.method == 'GET') {
            return _jsonRes(_cartJson(qty: 1));
          }
          if (request.url.path == '/api/v1/cart/items' &&
              request.method == 'PUT') {
            final gate = patchGate;
            if (gate != null) {
              await gate.future;
            }
            if (failNextPatch) {
              return _jsonRes(
                {
                  'error': {
                    'code': 'INSUFFICIENT_STOCK',
                    'message': 'Only 2 kg left in stock.',
                  },
                },
                409,
              );
            }
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            final qty = double.parse(body['quantity'].toString());
            return _jsonRes(_cartJson(qty: qty));
          }
          if (request.url.path == '/api/v1/cart/items/listing-1' &&
              request.method == 'DELETE') {
            return _jsonRes({'items': []});
          }
          return _jsonRes({});
        }),
      );

      final state = CustomerState(
        apiClient: client,
        isAuthenticated: true,
      );
      await state.loadCart();
      expect(state.serverCart?.items.first.quantity, 1.0);

      var loadingTriggered = false;
      state.addListener(() {
        if (state.isLoadingCart) loadingTriggered = true;
      });

      // 1. Optimistic increment while API is in-flight
      patchGate = Completer<void>();
      final incFuture = state.updateCartItemQuantity('listing-1', 2.0);
      expect(state.serverCart?.items.first.quantity, 2.0);
      expect(state.serverCart?.itemsSubtotalPkr, 240.0);
      expect(loadingTriggered, isFalse);

      patchGate.complete();
      await incFuture;
      expect(state.serverCart?.items.first.quantity, 2.0);
      expect(loadingTriggered, isFalse);

      // 2. API error triggers rollback to qty=2.0 and sets errorMessage
      patchGate = null;
      failNextPatch = true;
      await state.updateCartItemQuantity('listing-1', 3.0);
      expect(state.serverCart?.items.first.quantity, 2.0);
      expect(state.serverCart?.itemsSubtotalPkr, 240.0);
      expect(state.errorMessage, contains('Only 2 kg left in stock.'));
      expect(loadingTriggered, isFalse);

      // 3. Optimistic remove clears cart immediately without spinner
      failNextPatch = false;
      await state.removeCartItem('listing-1');
      expect(state.serverCart?.isEmpty, isTrue);
      expect(loadingTriggered, isFalse);
    });

    test('addToCart with different seller preserves 409 CART_SELLER_CONFLICT without overwriting cart',
        () async {
      SharedPreferences.setMockInitialValues({});
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'token-123',
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/cart' && request.method == 'GET') {
            return _jsonRes(_cartJson(qty: 1, sellerId: 'seller-1'));
          }
          if (request.url.path == '/api/v1/cart/items' &&
              request.method == 'PUT') {
            return _jsonRes(
              {
                'error': {
                  'code': 'CART_SELLER_CONFLICT',
                  'message': 'Cart already has items from Ali Sabzi.',
                },
              },
              409,
            );
          }
          return _jsonRes({});
        }),
      );

      final state = CustomerState(
        apiClient: client,
        isAuthenticated: true,
      );
      await state.loadCart();

      final otherListing = const ListingItem(
        id: 'listing-other',
        sellerId: 'seller-2',
        sellerCategoryId: 'cat-2',
        titleEn: 'Tomato',
        titleUr: 'ٹماٹر',
        pricePkr: 90,
        unitType: 'kg',
        stockMode: 'TOGGLE',
        sellerIsAvailable: true,
        effectiveIsAvailable: true,
      );

      final added = await state.addToCart(
        listing: otherListing,
        quantity: 1.0,
        confirmSellerSwitch: false,
      );
      expect(added, isFalse);
      expect(state.pendingConflict, isNotNull);
      expect(state.serverCart?.seller?.id, 'seller-1');
    });

    testWidgets('CartScreen shows SnackBar when optimistic increment rolls back',
        (tester) async {
      SharedPreferences.setMockInitialValues({});
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(
          accessToken: 'token-123',
          refreshToken: 'refresh-123',
          email: 'ali@example.com',
        ),
        handler: (request) async {
          if (request.url.path == '/api/v1/auth/me') {
            return _jsonRes(buildAuthMeJson());
          }
          if (request.url.path == '/api/v1/cart' && request.method == 'GET') {
            return _jsonRes(_cartJson(qty: 1));
          }
          if (request.url.path == '/api/v1/cart/items' &&
              request.method == 'PUT') {
            return _jsonRes(
              {
                'error': {
                  'code': 'INSUFFICIENT_STOCK',
                  'message': 'Stock limit exceeded.',
                },
              },
              409,
            );
          }
          return _jsonRes({});
        },
      );
      await harness.appState.bootstrap();
      final customerState = CustomerState(
        apiClient: harness.apiClient,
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
            home: Scaffold(body: CartScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Fresh Potato'), findsOneWidget);
      await tester.tap(find.byKey(const Key('cart_inc_listing-1')));
      await tester.pumpAndSettle();

      // Rolled back to qty 1 and SnackBar surfaced
      expect(customerState.serverCart?.items.first.quantity, 1.0);
      expect(find.textContaining('Stock limit exceeded.'), findsOneWidget);
    });
  });

  group('Shimmer Skeletons (Light & Dark Themes)', () {
    for (final brightness in [Brightness.light, Brightness.dark]) {
      testWidgets('renders all skeleton variants cleanly in $brightness theme',
          (tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: ThemeData(brightness: brightness),
            home: const Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    ShimmerBox(width: 120, height: 16),
                    ShopCardSkeleton(),
                    ListingRowSkeleton(),
                    OrderCardSkeleton(),
                  ],
                ),
              ),
            ),
          ),
        );

        // Use pump() instead of pumpAndSettle() because shimmer repeats infinitely.
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));

        expect(find.byType(ShimmerBox), findsWidgets);
        expect(find.byType(ShopCardSkeleton), findsOneWidget);
        expect(find.byType(ListingRowSkeleton), findsOneWidget);
        expect(find.byType(OrderCardSkeleton), findsOneWidget);
      });
    }
  });
}
