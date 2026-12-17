import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/models/discovery.dart';
import 'package:sabzi_wala/state/customer_state.dart';

http.Response _jsonRes(Object data, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(data)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

void main() {
  group('CustomerState', () {
    test('initDiscovery loads cities, areas, shops and snapManualLocation snaps',
        () async {
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => null,
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/cities') {
            return _jsonRes({
              'items': [
                {
                  'id': 'city-1',
                  'slug': 'faisalabad',
                  'name_en': 'Faisalabad',
                  'name_ur': 'فیصل آباد',
                  'timezone': 'Asia/Karachi',
                  'center_lat': 31.4504,
                  'center_lng': 73.1350,
                }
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
                }
              ],
            });
          }
          if (request.url.path == '/api/v1/discovery/shops') {
            return _jsonRes({
              'items': [
                {
                  'seller_id': 'seller-1',
                  'city_id': 'city-1',
                  'area_id': 'area-1',
                  'shop_name_en': 'Ali Sabzi',
                  'shop_name_ur': 'علی سبزی',
                  'shop_address': 'Street 1',
                  'lat': 31.41,
                  'lng': 73.11,
                  'distance_km': 0.5,
                  'is_currently_open': true,
                  'closed_reason_badge': null,
                  'pickup_enabled': true,
                  'delivery_enabled': true,
                  'delivery_fee_pkr': '50.00',
                  'min_order_amount_pkr': '200.00',
                  'rating_count': 4,
                  'avg_rating': 4.5,
                }
              ],
              'total': 1,
              'limit': 20,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path == '/api/v1/locations/snap') {
            return _jsonRes({
              'snapped': true,
              'threshold_km': 15.0,
              'area': {
                'id': 'area-2',
                'city_id': 'city-1',
                'name_en': 'Peoples Colony',
                'name_ur': 'پیپلز کالونی',
                'centroid_lat': 31.42,
                'centroid_lng': 73.12,
                'distance_km': 0.8,
              },
              'nearest_area': null,
            });
          }
          return http.Response('{}', 200);
        }),
      );

      final state = CustomerState(apiClient: client);
      await state.initDiscovery();

      expect(state.cities.length, 1);
      expect(state.areas.length, 1);
      expect(state.shops.length, 1);
      expect(state.shops.first.shopNameEn, 'Ali Sabzi');

      final snap = await state.snapManualLocation(31.42, 73.12);
      expect(snap?.snapped, isTrue);
      expect(state.selectedArea?.id, 'area-2');
    });

    test('guest cart enforces 1-seller conflict and merges on sign-in',
        () async {
      final recordedBodies = <Map<String, dynamic>>[];
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt-token',
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/cart/merge') {
            recordedBodies
                .add(jsonDecode(request.body) as Map<String, dynamic>);
            return _jsonRes({
              'cart': {
                'cart_id': 'cart-1',
                'seller': {
                  'id': 'seller-2',
                  'shop_name_en': 'Bilal Mart',
                  'shop_name_ur': 'بلال مارٹ',
                  'verification_status': 'VERIFIED_ACTIVE',
                  'pickup_enabled': true,
                  'delivery_enabled': true,
                  'default_delivery_fee_pkr': '40.00',
                  'is_currently_open': true,
                },
                'fulfilment_type': 'DELIVERY',
                'items': [
                  {
                    'listing_id': 'list-2',
                    'title_en': 'Onion',
                    'title_ur': 'پیاز',
                    'unit_type': 'KG',
                    'unit_price_pkr': '100.00',
                    'quantity': '2.000',
                    'line_total_pkr': '200.00',
                    'stock_mode': 'UNLIMITED',
                    'effective_is_available': true,
                    'is_quantity_available': true,
                  }
                ],
                'items_subtotal_pkr': '200.00',
                'delivery_fee_pkr': '40.00',
                'platform_fee_pkr': '10.00',
                'estimated_total_pkr': '250.00',
                'meets_min_order': true,
                'has_unavailable_items': false,
              },
              'skipped_items': const [],
              'warnings': const [],
            });
          }
          return http.Response('{}', 200);
        }),
      );

      final state = CustomerState(apiClient: client, isAuthenticated: false);
      const item1 = ListingItem(
        id: 'list-1',
        sellerId: 'seller-1',
        sellerCategoryId: 'cat-1',
        titleEn: 'Potato',
        titleUr: 'آلو',
        pricePkr: 80,
        unitType: 'KG',
        stockMode: 'UNLIMITED',
        sellerIsAvailable: true,
        effectiveIsAvailable: true,
      );
      const item2 = ListingItem(
        id: 'list-2',
        sellerId: 'seller-2',
        sellerCategoryId: 'cat-2',
        titleEn: 'Onion',
        titleUr: 'پیاز',
        pricePkr: 100,
        unitType: 'KG',
        stockMode: 'UNLIMITED',
        sellerIsAvailable: true,
        effectiveIsAvailable: true,
      );

      expect(await state.addToCart(listing: item1, quantity: 1), isTrue);
      expect(state.cartBadgeCount, 1);

      // Adding from another seller triggers conflict
      expect(await state.addToCart(listing: item2, quantity: 2), isFalse);
      expect(state.pendingConflict, isNotNull);

      // Confirm switch replaces guest cart
      expect(
        await state.addToCart(
          listing: item2,
          quantity: 2,
          confirmSellerSwitch: true,
        ),
        isTrue,
      );
      expect(state.guestItems.length, 1);
      expect(state.guestItems.first.listingId, 'list-2');

      // Sign in merges guest cart
      state.setAuthenticated(true);
      await state.mergeGuestCartOnSignIn();
      expect(recordedBodies.length, 1);
      expect(recordedBodies.first['items'], [
        {'listing_id': 'list-2', 'quantity': '2.000'}
      ]);
      expect(state.guestItems, isEmpty);
      expect(state.serverCart?.items.length, 1);
    });

    test('authenticated cart handles 409 CART_SELLER_CONFLICT and maps errors',
        () async {
      int putCalls = 0;
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt-token',
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/cart/items') {
            putCalls += 1;
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            if (body['confirm_seller_switch'] != true) {
              return http.Response(
                jsonEncode({
                  'error': {
                    'code': 'CART_SELLER_CONFLICT',
                    'message': 'Cart belongs to another seller.',
                  },
                }),
                409,
              );
            }
            return _jsonRes({
              'cart_id': 'cart-1',
              'items': [
                {
                  'listing_id': 'list-2',
                  'title_en': 'Tomato',
                  'title_ur': 'ٹماٹر',
                  'unit_type': 'KG',
                  'unit_price_pkr': '120.00',
                  'quantity': '1.000',
                  'line_total_pkr': '120.00',
                  'stock_mode': 'UNLIMITED',
                  'effective_is_available': true,
                  'is_quantity_available': true,
                }
              ],
              'items_subtotal_pkr': '120.00',
              'platform_fee_pkr': '0.00',
              'estimated_total_pkr': '120.00',
            });
          }
          if (request.url.path == '/api/v1/orders') {
            return http.Response(
              jsonEncode({
                'error': {
                  'code': 'VALIDATION_ERROR',
                  'message': 'Invalid phone number.',
                },
              }),
              422,
            );
          }
          return http.Response('{}', 200);
        }),
      );

      final state = CustomerState(apiClient: client, isAuthenticated: true);
      const listing = ListingItem(
        id: 'list-2',
        sellerId: 'seller-2',
        sellerCategoryId: 'cat-2',
        titleEn: 'Tomato',
        titleUr: 'ٹماٹر',
        pricePkr: 120,
        unitType: 'KG',
        stockMode: 'UNLIMITED',
        sellerIsAvailable: true,
        effectiveIsAvailable: true,
      );

      expect(await state.addToCart(listing: listing, quantity: 1), isFalse);
      expect(state.pendingConflict, isNotNull);

      expect(await state.resolveConflictAndSwitch(), isTrue);
      expect(putCalls, 2);
      expect(state.serverCart?.items.length, 1);

      await state.loadOrders(); // 200 {}
      final order = await state.placeOrder(
        contactPhone: 'bad',
        unavailablePref: 'ASK_ME_FIRST',
        idempotencyKey: 'key-1',
      );
      expect(order, isNull);
      expect(state.errorMessage, 'Invalid phone number.');
    });
  });
}
