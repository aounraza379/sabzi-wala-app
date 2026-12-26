import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:provider/provider.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/screens/seller_catalogue_screen.dart';
import 'package:sabzi_wala/screens/seller_onboarding_screen.dart';
import 'package:sabzi_wala/screens/seller_shell.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/seller_state.dart';

import 'fakes.dart';

http.Response _json(Map<String, dynamic> body, [int status = 200]) =>
    http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _sellerProfileWithNotes(String status, String adminNotes) {
  return {
    'seller_id': 'seller-1',
    'user_id': 'user-1',
    'city_id': 'city-1',
    'area_id': 'area-1',
    'shop_name_en': 'Faisalabad Sabzi',
    'shop_name_ur': 'فیصل آباد سبزی',
    'owner_full_name': 'Tariq',
    'contact_phone': '+923001234567',
    'shop_address': 'Shop 5, Sabzi Mandi',
    'verification_status': status,
    'pickup_enabled': true,
    'delivery_enabled': true,
    'default_delivery_fee_pkr': '50.00',
    'rating_count': 0,
    'rating_sum': 0,
    'availability': {'is_manually_open': true},
    'latest_verification_request': {
      'id': 'req-1',
      'verification_tier': 'BASIC',
      'status': 'REJECTED',
      'admin_notes': adminNotes,
      'created_at': '2026-12-20T10:00:00Z',
      'documents': [],
    },
    'opening_hours': [],
    'service_areas': [],
    'created_at': '2026-12-20T09:00:00Z',
    'updated_at': '2026-12-20T10:00:00Z',
  };
}

Widget _wrapWithProviders({
  required AppState appState,
  required SellerState sellerState,
  required Widget child,
}) {
  return MultiProvider(
    providers: [
      ChangeNotifierProvider<AppState>.value(value: appState),
      ChangeNotifierProvider<SellerState>.value(value: sellerState),
    ],
    child: MaterialApp(
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: const [Locale('en'), Locale('ur')],
      home: Scaffold(body: child),
    ),
  );
}

void main() {
  group('Batch 2 — SellerStatus enum', () {
    test('parses ON_HOLD, REJECTED, and ADDITIONAL_VERIFICATION_REQUIRED', () {
      expect(SellerStatus.fromApi('ON_HOLD'), SellerStatus.onHold);
      expect(SellerStatus.fromApi('REJECTED'), SellerStatus.rejected);
      expect(
        SellerStatus.fromApi('ADDITIONAL_VERIFICATION_REQUIRED'),
        SellerStatus.additionalVerificationRequired,
      );
      expect(SellerStatus.onHold.apiValue, 'ON_HOLD');
      expect(SellerStatus.rejected.apiValue, 'REJECTED');
      expect(
        SellerStatus.additionalVerificationRequired.apiValue,
        'ADDITIONAL_VERIFICATION_REQUIRED',
      );
    });
  });

  group('Batch 2 — SellerShell verification re-submission loop', () {
    testWidgets(
      'PENDING_VERIFICATION shows Under Review card with Refresh button',
      (tester) async {
        var authMeCalls = 0;
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              authMeCalls++;
              return _json(
                buildAuthMeJson(
                  roles: const ['customer', 'seller'],
                  sellerStatus: 'PENDING_VERIFICATION',
                ),
              );
            }
            return _json({});
          },
        );
        await harness.appState.bootstrap();
        final sellerState = SellerState(
          apiClient: harness.apiClient,
          isAuthenticated: true,
        );

        await tester.pumpWidget(
          _wrapWithProviders(
            appState: harness.appState,
            sellerState: sellerState,
            child: const SellerShell(
              sellerStatus: SellerStatus.pendingVerification,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('seller_status_pending')), findsOneWidget);
        expect(find.text('Under Review'), findsOneWidget);
        expect(
          find.byKey(const Key('seller_pending_refresh_btn')),
          findsOneWidget,
        );

        final callsBefore = authMeCalls;
        await tester.tap(find.byKey(const Key('seller_pending_refresh_btn')));
        await tester.pumpAndSettle();
        expect(authMeCalls, greaterThan(callsBefore));
      },
    );

    testWidgets(
      'ON_HOLD & REJECTED display adminNotes and allow Fix & Re-submit Documents',
      (tester) async {
        for (final status in [SellerStatus.onHold, SellerStatus.rejected]) {
          final recorded = <http.Request>[];
          final harness = TestHarness(
            initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
            handler: (request) async {
              recorded.add(request);
              if (request.url.path == '/api/v1/auth/me') {
                return _json(
                  buildAuthMeJson(
                    roles: const ['customer', 'seller'],
                    sellerStatus: status.apiValue,
                  ),
                );
              }
              if (request.url.path == '/api/v1/seller/profile') {
                return _json(
                  _sellerProfileWithNotes(
                    status.apiValue,
                    'Please re-upload a clear CNIC front photo',
                  ),
                );
              }
              if (request.url.path == '/api/v1/seller/onboarding/upload-url') {
                return _json({
                  'bucket': 'seller-docs',
                  'storage_path': 'u1/cnic.jpg',
                  'upload_url': 'https://storage.test/upload/cnic',
                  'expires_in_seconds': 300,
                });
              }
              return _json({});
            },
          );
          await harness.appState.bootstrap();
          final sellerState = SellerState(
            apiClient: harness.apiClient,
            isAuthenticated: true,
          );

          await tester.pumpWidget(
            _wrapWithProviders(
              appState: harness.appState,
              sellerState: sellerState,
              child: SellerShell(
                sellerStatus: status,
                docPicker: (_) async => const PickedDocBytes(
                  bytes: [1, 2, 3, 4],
                  mimeType: 'image/jpeg',
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();

          expect(find.byKey(const Key('seller_admin_notes_box')), findsOneWidget);
          expect(
            find.text('Please re-upload a clear CNIC front photo'),
            findsOneWidget,
          );
          expect(
            find.byKey(const Key('seller_resubmit_docs_btn')),
            findsOneWidget,
          );

          await tester.tap(find.byKey(const Key('seller_resubmit_docs_btn')));
          await tester.pumpAndSettle();

          await tester.tap(find.byKey(const Key('upload_doc_btn')));
          await tester.pumpAndSettle();
          await tester.tap(find.byKey(const Key('additional_docs_submit_btn')));
          await tester.pumpAndSettle();

          expect(
            recorded.any(
              (r) =>
                  r.method == 'POST' &&
                  r.url.path == '/api/v1/seller/verification/additional',
            ),
            isTrue,
          );
        }
      },
    );
  });

  group('Batch 2 — Suggest Global Product & Quick Import Vegetables', () {
    testWidgets(
      'Suggest Global dialog has no UUID field, omits category ID, and shows SnackBar',
      (tester) async {
        Map<String, dynamic>? sentBody;
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
          handler: (request) async {
            if (request.url.path == '/api/v1/seller/categories') {
              return _json({
                'items': [
                  {
                    'id': 'cat-1',
                    'seller_id': 'seller-1',
                    'name_en': 'Daily Sabzi',
                    'name_ur': 'روزمرہ سبزی',
                    'display_order': 1,
                    'is_active': true,
                    'created_at': '2026-12-20T09:00:00Z',
                  },
                ],
              });
            }
            if (request.url.path == '/api/v1/seller/listings') {
              return _json({'items': []});
            }
            if (request.url.path == '/api/v1/seller/global-product-suggestions' &&
                request.method == 'POST') {
              sentBody = jsonDecode(request.body) as Map<String, dynamic>;
              return _json({
                'id': 'sugg-1',
                'seller_id': 'seller-1',
                'suggested_marketplace_category_id': 'mcat-veg',
                'suggested_name_en': 'Desi Kachnar',
                'suggested_name_ur': 'دیسی کچنار',
                'suggested_unit_type': 'kg',
                'status': 'PENDING',
                'created_at': '2026-12-20T10:00:00Z',
              }, 201);
            }
            return _json({});
          },
        );
        final sellerState = SellerState(
          apiClient: harness.apiClient,
          isAuthenticated: true,
        );

        await tester.pumpWidget(
          _wrapWithProviders(
            appState: harness.appState,
            sellerState: sellerState,
            child: const SellerCatalogueScreen(),
          ),
        );
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('suggest_global_btn')));
        await tester.pumpAndSettle();

        // Raw UUID field must not exist
        expect(find.byKey(const Key('suggest_mcat_field')), findsNothing);
        expect(find.text('Marketplace Category ID'), findsNothing);

        await tester.enterText(
          find.byKey(const Key('suggest_name_en_field')),
          'Desi Kachnar',
        );
        await tester.enterText(
          find.byKey(const Key('suggest_name_ur_field')),
          'دیسی کچنار',
        );
        await tester.enterText(
          find.byKey(const Key('suggest_notes_field')),
          'Spring seasonal item',
        );
        await tester.tap(find.byKey(const Key('suggest_submit_btn')));
        await tester.pumpAndSettle();

        expect(sentBody, isNotNull);
        expect(sentBody!.containsKey('suggested_marketplace_category_id'), isFalse);
        expect(sentBody!['suggested_name_en'], 'Desi Kachnar');
        expect(
          find.text('Suggestion submitted for Admin approval!'),
          findsOneWidget,
        );
      },
    );

    testWidgets(
      'Quick Import Vegetables paginates global products, supports Starter Pack, skips already-listed, and bulk imports',
      (tester) async {
        final createdListings = <Map<String, dynamic>>[];
        final page1Items = [
          {
            'id': 'gp-aloo',
            'marketplace_category_id': 'mcat-veg',
            'canonical_name_en': 'Potato',
            'canonical_name_ur': 'آلو',
            'roman_urdu_aliases': 'aloo aalu',
            'default_unit_type': 'kg',
            'current_version': 1,
            'updated_at': '2026-12-20T09:00:00Z',
          },
          {
            'id': 'gp-pyaz',
            'marketplace_category_id': 'mcat-veg',
            'canonical_name_en': 'Onion',
            'canonical_name_ur': 'پیاز',
            'roman_urdu_aliases': 'pyaz piyaz',
            'default_unit_type': 'kg',
            'current_version': 1,
            'updated_at': '2026-12-20T09:00:00Z',
          },
          {
            'id': 'gp-karela',
            'marketplace_category_id': 'mcat-veg',
            'canonical_name_en': 'Bitter Gourd',
            'canonical_name_ur': 'کریلا',
            'roman_urdu_aliases': 'karela',
            'default_unit_type': 'kg',
            'current_version': 1,
            'updated_at': '2026-12-20T09:00:00Z',
          },
        ];
        final page2Items = [
          {
            'id': 'gp-bhindi',
            'marketplace_category_id': 'mcat-veg',
            'canonical_name_en': 'Okra',
            'canonical_name_ur': 'بھنڈی',
            'roman_urdu_aliases': 'bhindi ladyfinger',
            'default_unit_type': 'kg',
            'current_version': 1,
            'updated_at': '2026-12-20T09:00:00Z',
          },
        ];

        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
          handler: (request) async {
            if (request.url.path == '/api/v1/seller/categories') {
              return _json({
                'items': [
                  {
                    'id': 'cat-1',
                    'seller_id': 'seller-1',
                    'name_en': 'Daily Sabzi',
                    'name_ur': 'روزمرہ سبزی',
                    'display_order': 1,
                    'is_active': true,
                    'created_at': '2026-12-20T09:00:00Z',
                  },
                ],
              });
            }
            if (request.url.path == '/api/v1/seller/listings' &&
                request.method == 'GET') {
              // Potato is already listed
              return _json({
                'items': [
                  {
                    'id': 'list-1',
                    'seller_id': 'seller-1',
                    'global_product_id': 'gp-aloo',
                    'seller_category_id': 'cat-1',
                    'title_en': 'Potato',
                    'title_ur': 'آلو',
                    'price_pkr': '90.00',
                    'unit_type': 'kg',
                    'stock_mode': 'TOGGLE',
                    'seller_is_available': true,
                    'effective_is_available': true,
                    'has_newer_global_version': false,
                    'moderation_status': 'ACTIVE',
                    'created_at': '2026-12-20T09:00:00Z',
                    'updated_at': '2026-12-20T09:00:00Z',
                  },
                ],
              });
            }
            if (request.url.path == '/api/v1/seller/global-products') {
              final offset =
                  int.tryParse(request.url.queryParameters['offset'] ?? '0') ??
                      0;
              if (offset == 0) {
                return _json({
                  'items': page1Items,
                  'total': 4,
                  'limit': 30,
                  'offset': 0,
                  'has_more': true,
                });
              }
              return _json({
                'items': page2Items,
                'total': 4,
                'limit': 30,
                'offset': 30,
                'has_more': false,
              });
            }
            if (request.url.path == '/api/v1/seller/listings' &&
                request.method == 'POST') {
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              createdListings.add(body);
              return _json({
                'listing': {
                  'id': 'new-${createdListings.length}',
                  'seller_id': 'seller-1',
                  'global_product_id': body['global_product_id'],
                  'seller_category_id': body['seller_category_id'],
                  'title_en': body['title_en'],
                  'title_ur': body['title_ur'],
                  'price_pkr': body['price_pkr'],
                  'unit_type': body['unit_type'],
                  'stock_mode': body['stock_mode'],
                  'seller_is_available': true,
                  'effective_is_available': true,
                  'has_newer_global_version': false,
                  'moderation_status': 'ACTIVE',
                  'created_at': '2026-12-20T09:00:00Z',
                  'updated_at': '2026-12-20T09:00:00Z',
                },
                'warning_code': null,
                'warning_message': null,
              }, 201);
            }
            return _json({});
          },
        );
        final sellerState = SellerState(
          apiClient: harness.apiClient,
          isAuthenticated: true,
        );

        await tester.pumpWidget(
          _wrapWithProviders(
            appState: harness.appState,
            sellerState: sellerState,
            child: const SellerCatalogueScreen(),
          ),
        );
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('quick_import_veg_btn')));
        await tester.pumpAndSettle();

        // Both pages loaded (Potato, Onion, Bitter Gourd from page 1 + Okra from page 2)
        expect(find.textContaining('Already listed'), findsOneWidget);
        expect(find.textContaining('Okra'), findsOneWidget);

        // Tap Starter Pack -> selects Onion & Okra (skips Potato since already listed, skips Bitter Gourd)
        await tester.tap(find.byKey(const Key('starter_pack_btn')));
        await tester.pumpAndSettle();

        expect(find.text('Import Selected (2)'), findsOneWidget);

        // Enter prices for Onion and Okra (scroll to Okra if below viewport)
        await tester.enterText(
          find.byKey(const Key('quick_import_price_gp-pyaz')),
          '120',
        );
        await tester.scrollUntilVisible(
          find.byKey(const Key('quick_import_price_gp-bhindi')),
          150,
          scrollable: find
              .descendant(
                of: find.byType(ListView).last,
                matching: find.byType(Scrollable),
              )
              .first,
        );
        await tester.enterText(
          find.byKey(const Key('quick_import_price_gp-bhindi')),
          '180',
        );
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('quick_import_submit_btn')));
        await tester.pumpAndSettle();

        expect(createdListings.length, 2);
        expect(
          createdListings.map((e) => e['global_product_id']).toSet(),
          equals({'gp-pyaz', 'gp-bhindi'}),
        );
        expect(find.text('Imported 2 vegetables!'), findsOneWidget);
      },
    );
  });
}
