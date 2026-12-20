import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:sabzi_wala/app.dart';

import 'fakes.dart';

http.Response _jsonRes(Object data, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(data)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

void main() {
  group('Customer & Guest Discovery, Shop, Price Compare, Cart Merge', () {
    testWidgets(
        'guest browses open/closed shops, compares prices, adds to cart, and merges on sign-in',
        (tester) async {
      bool mergeCalled = false;
      final recordedQueries = <Uri>[];

      final harness = TestHarness(
        handler: (request) async {
          recordedQueries.add(request.url);
          if (request.url.path == '/api/v1/auth/me') {
            return _jsonRes(buildAuthMeJson());
          }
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
                  'seller_id': 'seller-open',
                  'city_id': 'city-1',
                  'area_id': 'area-1',
                  'shop_name_en': 'Fresh Mandi',
                  'shop_name_ur': 'فریش منڈی',
                  'shop_address': 'Block A',
                  'lat': 31.41,
                  'lng': 73.11,
                  'distance_km': 1.2,
                  'is_currently_open': true,
                  'closed_reason_badge': null,
                  'pickup_enabled': true,
                  'delivery_enabled': true,
                  'delivery_fee_pkr': '50.00',
                  'min_order_amount_pkr': '100.00',
                  'rating_count': 10,
                  'avg_rating': 4.8,
                },
                {
                  'seller_id': 'seller-closed',
                  'city_id': 'city-1',
                  'area_id': 'area-1',
                  'shop_name_en': 'Closed Shop',
                  'shop_name_ur': 'بند دکان',
                  'shop_address': 'Block B',
                  'lat': 31.42,
                  'lng': 73.12,
                  'distance_km': 2.0,
                  'is_currently_open': false,
                  'closed_reason_badge': 'VACATION',
                  'pickup_enabled': true,
                  'delivery_enabled': true,
                  'delivery_fee_pkr': '0.00',
                  'min_order_amount_pkr': null,
                  'rating_count': 0,
                  'avg_rating': null,
                },
              ],
              'total': 2,
              'limit': 20,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path == '/api/v1/discovery/shops/seller-open') {
            return _jsonRes({
              'seller_id': 'seller-open',
              'city_id': 'city-1',
              'area_id': 'area-1',
              'shop_name_en': 'Fresh Mandi',
              'shop_name_ur': 'فریش منڈی',
              'shop_address': 'Block A',
              'lat': 31.41,
              'lng': 73.11,
              'distance_km': 1.2,
              'is_currently_open': true,
              'closed_reason_badge': null,
              'pickup_enabled': true,
              'delivery_enabled': true,
              'default_delivery_fee_pkr': '50.00',
              'effective_delivery_fee_pkr': '50.00',
              'min_order_amount_pkr': '100.00',
              'rating_count': 10,
              'avg_rating': 4.8,
              'opening_hours': const [],
              'service_areas': const [],
              'seller_categories': const [],
            });
          }
          if (request.url.path ==
              '/api/v1/discovery/shops/seller-open/listings') {
            return _jsonRes({
              'items': [
                {
                  'id': 'list-1',
                  'seller_id': 'seller-open',
                  'global_product_id': 'gp-1',
                  'seller_category_id': 'cat-1',
                  'title_en': 'Red Potato',
                  'title_ur': 'لال آلو',
                  'price_pkr': '90.00',
                  'unit_type': 'KG',
                  'normalized_base_unit': 'KG',
                  'normalized_unit_price_pkr': '90.00',
                  'stock_mode': 'LIMITED',
                  'stock_qty': '12.000',
                  'seller_is_available': true,
                  'effective_is_available': true,
                }
              ],
              'total': 1,
              'limit': 30,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path ==
              '/api/v1/discovery/shops/seller-open/reviews') {
            return _jsonRes({
              'seller_id': 'seller-open',
              'rating_count': 1,
              'avg_rating': 5.0,
              'items': [
                {
                  'id': 'rev-1',
                  'rating': 5,
                  'comment_text': 'Fresh vegetables!',
                  'image_paths': const [],
                  'reviewer_display_name': 'Ahmed',
                  'created_at': '2026-12-01T10:00:00Z',
                }
              ],
              'total': 1,
              'limit': 30,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path ==
              '/api/v1/discovery/global-products/gp-1/compare') {
            return _jsonRes({
              'global_product': {
                'id': 'gp-1',
                'marketplace_category_id': 'mcat-1',
                'canonical_name_en': 'Potato',
                'canonical_name_ur': 'آلو',
                'roman_urdu_aliases': 'aloo',
                'default_unit_type': 'KG',
              },
              'items': [
                {
                  'listing_id': 'list-1',
                  'seller_id': 'seller-open',
                  'shop_name_en': 'Fresh Mandi',
                  'shop_name_ur': 'فریش منڈی',
                  'title_en': 'Red Potato',
                  'title_ur': 'لال آلو',
                  'price_pkr': '90.00',
                  'unit_type': 'KG',
                  'normalized_base_unit': 'KG',
                  'normalized_unit_price_pkr': '90.00',
                  'stock_mode': 'LIMITED',
                  'stock_qty': '12.000',
                  'distance_km': 1.2,
                  'is_currently_open': true,
                  'delivery_fee_pkr': '50.00',
                }
              ],
              'total': 1,
              'limit': 30,
              'offset': 0,
              'has_more': false,
            });
          }
          if (request.url.path == '/api/v1/cart/merge') {
            mergeCalled = true;
            return _jsonRes({
              'cart': {
                'cart_id': 'cart-1',
                'items': const [],
                'items_subtotal_pkr': '0.00',
                'platform_fee_pkr': '0.00',
                'estimated_total_pkr': '0.00',
              },
              'skipped_items': const [],
              'warnings': const [],
            });
          }
          return http.Response('{}', 200);
        },
      );

      await harness.appState.bootstrap();
      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      // Enter Guest Mode
      await tester.tap(find.byKey(const Key('continue_as_guest_button')));
      await tester.pumpAndSettle();

      // Open shop + closed shop with friendly Vacation badge rendered
      expect(find.text('Fresh Mandi'), findsOneWidget);
      expect(find.text('Closed Shop'), findsOneWidget);
      expect(find.text('Vacation'), findsOneWidget);

      // Toggle PICKUP & city_wide
      await tester.tap(find.byKey(const Key('fulfilment_pickup')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('city_wide_toggle')));
      await tester.pumpAndSettle();
      expect(
        recordedQueries.any(
          (u) =>
              u.path == '/api/v1/discovery/shops' &&
              u.queryParameters['fulfilment_type'] == 'PICKUP' &&
              u.queryParameters['city_wide'] == 'true',
        ),
        isTrue,
      );

      // Open Fresh Mandi ShopScreen
      await tester.tap(find.byKey(const Key('shop_card_seller-open')));
      await tester.pumpAndSettle();
      expect(find.text('Red Potato'), findsOneWidget);

      // Open CompareScreen
      await tester.tap(find.byKey(const Key('compare_prices_list-1')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Price Comparison'), findsOneWidget);
      expect(find.textContaining('Rs 90 / KG'), findsOneWidget);

      // Back to ShopScreen and add to guest cart
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('add_to_cart_list-1')));
      await tester.pumpAndSettle();

      // Back to GuestShell and open Cart tab
      await tester.pageBack();
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('nav_cart')));
      await tester.pumpAndSettle();

      expect(find.text('Red Potato'), findsOneWidget);
      expect(find.byKey(const Key('cart_sign_in_button')), findsOneWidget);

      // Sign in from Cart -> triggers POST /api/v1/cart/merge
      await tester.tap(find.byKey(const Key('cart_sign_in_button')));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const Key('email_field')),
        'buyer@example.com',
      );
      await tester.enterText(
        find.byKey(const Key('password_field')),
        'Pass1234!',
      );
      await tester.tap(find.byKey(const Key('auth_submit_button')));
      await tester.pumpAndSettle();

      expect(mergeCalled, isTrue);
    });
  });
}
