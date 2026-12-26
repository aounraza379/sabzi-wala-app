import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:provider/provider.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/screens/seller_onboarding_screen.dart';
import 'package:sabzi_wala/screens/seller_setup_screen.dart';
import 'package:sabzi_wala/screens/seller_shell.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/seller_state.dart';

import 'fakes.dart';

http.Response _jsonResponse(Object body, [int status = 200]) {
  return http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    status,
    headers: const {'content-type': 'application/json; charset=utf-8'},
  );
}

Map<String, dynamic> _sellerProfileJson() {
  return {
    'seller_id': 'seller-1',
    'user_id': 'user-1',
    'city_id': 'city-1',
    'area_id': 'area-1',
    'shop_name_en': 'Green Mandi',
    'shop_name_ur': 'گرین منڈی',
    'owner_full_name': 'Ali',
    'contact_phone': '+923001234567',
    'shop_address': 'Street 1',
    'lat': 31.45,
    'lng': 73.13,
    'verification_status': 'VERIFIED_ACTIVE',
    'pickup_enabled': true,
    'delivery_enabled': true,
    'max_delivery_radius_km': '5.00',
    'default_delivery_fee_pkr': '50.00',
    'min_order_amount_pkr': '200.00',
    'rating_count': 0,
    'rating_sum': 0,
    'availability': {
      'is_manually_open': true,
      'temp_closed_until': null,
      'temp_close_reason': null,
      'vacation_start_date': null,
      'vacation_end_date': null,
    },
    'opening_hours': [
      {
        'id': 'oh-1',
        'day_of_week': 0,
        'open_time': '08:00:00',
        'close_time': '20:00:00',
      },
    ],
    'service_areas': [
      {
        'area_id': 'area-1',
        'area_name_en': 'Peoples Colony',
        'area_name_ur': 'پیپلز کالونی',
        'delivery_fee_override_pkr': '40.00',
        'created_at': '2026-12-17T00:00:00Z',
      },
    ],
    'created_at': '2026-12-17T00:00:00Z',
    'updated_at': '2026-12-17T00:00:00Z',
  };
}

void main() {
  group('Seller onboarding & setup widgets', () {
    testWidgets(
        'SellerStatus.none uploads doc, submits onboarding, and refreshes auth/me',
        (tester) async {
      String currentSellerStatus = 'NONE';
      final recorded = <http.Request>[];

      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/auth/me') {
            return http.Response(
              jsonEncode(
                buildAuthMeJson(
                  roles: const ['customer', 'seller'],
                  sellerStatus: currentSellerStatus,
                ),
              ),
              200,
            );
          }
          if (request.url.path == '/api/v1/cities') {
            return _jsonResponse({
              'items': [
                {
                  'id': 'city-1',
                  'name_en': 'Faisalabad',
                  'name_ur': 'فیصل آباد',
                },
              ],
            });
          }
          if (request.url.path == '/api/v1/cities/city-1/areas') {
            return _jsonResponse({
              'items': [
                {
                  'id': 'area-1',
                  'city_id': 'city-1',
                  'name_en': 'Peoples Colony',
                  'name_ur': 'پیپلز کالونی',
                },
              ],
            });
          }
          if (request.url.path == '/api/v1/seller/onboarding/upload-url') {
            return http.Response(
              jsonEncode({
                'bucket': 'seller-docs',
                'storage_path': 'u1/cnic.jpg',
                'upload_url': 'https://storage.test/upload/cnic',
                'expires_in_seconds': 600,
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/seller/onboarding') {
            currentSellerStatus = 'PENDING_VERIFICATION';
            return http.Response(
              jsonEncode({'verification_status': 'PENDING_VERIFICATION'}),
              201,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await harness.appState.bootstrap();
      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        MultiProvider(
          providers: [
            ChangeNotifierProvider<AppState>.value(value: harness.appState),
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
            home: Scaffold(
              body: Consumer<AppState>(
                builder: (context, appState, _) => SellerShell(
                  sellerStatus: appState.sellerStatus,
                  docPicker: (_) async => const PickedDocBytes(
                    bytes: [1, 2, 3],
                    mimeType: 'image/jpeg',
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('seller_status_none')), findsOneWidget);

      await tester.tap(find.byKey(const Key('onboarding_city_dropdown')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Faisalabad').last);
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('onboarding_area_dropdown')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Peoples Colony').last);
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const Key('onboarding_shop_name_en')),
        'Ali Sabzi',
      );
      await tester.enterText(
        find.byKey(const Key('onboarding_shop_name_ur')),
        'علی سبزی',
      );
      await tester.enterText(
        find.byKey(const Key('onboarding_owner_name')),
        'Ali Hassan',
      );
      await tester.enterText(
        find.byKey(const Key('onboarding_contact_phone')),
        '+923001234567',
      );
      await tester.enterText(
        find.byKey(const Key('onboarding_shop_address')),
        'Plot 12, Main Road',
      );

      final uploadBtn = find.byKey(const Key('upload_doc_btn'));
      await tester.ensureVisible(uploadBtn);
      await tester.tap(uploadBtn);
      await tester.pumpAndSettle();
      expect(sellerState.uploadedDocs.length, 1);

      final submitBtn = find.byKey(const Key('onboarding_submit_btn'));
      await tester.ensureVisible(submitBtn);
      await tester.tap(submitBtn);
      await tester.pumpAndSettle();

      expect(
        recorded.any((r) => r.url.path == '/api/v1/seller/onboarding'),
        isTrue,
      );
      expect(harness.appState.sellerStatus, SellerStatus.pendingVerification);
      expect(find.byKey(const Key('seller_status_pending')), findsOneWidget);
    });

    testWidgets(
        'SellerStatus.additionalVerificationRequired submits additional docs',
        (tester) async {
      final recorded = <http.Request>[];
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/auth/me') {
            return http.Response(
              jsonEncode(
                buildAuthMeJson(
                  roles: const ['customer', 'seller'],
                  sellerStatus: 'ADDITIONAL_VERIFICATION_REQUIRED',
                ),
              ),
              200,
            );
          }
          if (request.url.path == '/api/v1/seller/profile') {
            return _jsonResponse(_sellerProfileJson());
          }
          if (request.url.path == '/api/v1/seller/onboarding/upload-url') {
            return http.Response(
              jsonEncode({
                'bucket': 'seller-docs',
                'storage_path': 'u1/bill.jpg',
                'upload_url': 'https://storage.test/upload/bill',
                'expires_in_seconds': 600,
              }),
              200,
            );
          }
          return http.Response('{}', 200);
        },
      );

      await harness.appState.bootstrap();
      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        MultiProvider(
          providers: [
            ChangeNotifierProvider<AppState>.value(value: harness.appState),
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
            home: Scaffold(
              body: SellerShell(
                sellerStatus: SellerStatus.additionalVerificationRequired,
                docPicker: (_) async => const PickedDocBytes(
                  bytes: [9, 8, 7],
                  mimeType: 'image/jpeg',
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('seller_resubmit_docs_btn')));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('upload_doc_btn')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('additional_docs_submit_btn')));
      await tester.pumpAndSettle();

      expect(
        recorded.any(
          (r) => r.url.path == '/api/v1/seller/verification/additional',
        ),
        isTrue,
      );
    });

    testWidgets(
        'SellerSetupScreen saves profile, availability, hours, and service areas',
        (tester) async {
      final recorded = <http.Request>[];
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
        handler: (request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/seller/profile' &&
              request.method == 'GET') {
            return _jsonResponse(_sellerProfileJson());
          }
          if (request.url.path == '/api/v1/cities/city-1/areas') {
            return _jsonResponse({
              'items': [
                {
                  'id': 'area-1',
                  'city_id': 'city-1',
                  'name_en': 'Peoples Colony',
                  'name_ur': 'پیپلز کالونی',
                },
              ],
            });
          }
          if (request.url.path == '/api/v1/seller/opening-hours') {
            return http.Response(jsonEncode({'slots': []}), 200);
          }
          if (request.url.path == '/api/v1/seller/service-areas') {
            return http.Response(jsonEncode({'areas': []}), 200);
          }
          return http.Response('{}', 200);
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
            home: Scaffold(body: SellerSetupScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final listFinder = find.byType(Scrollable).first;

      final profileBtn = find.byKey(const Key('setup_save_profile_btn'));
      await tester.scrollUntilVisible(profileBtn, 200, scrollable: listFinder);
      await tester.ensureVisible(profileBtn);
      await tester.pumpAndSettle();
      await tester.tap(profileBtn);
      await tester.pumpAndSettle();

      final availBtn = find.byKey(const Key('setup_save_availability_btn'));
      await tester.scrollUntilVisible(availBtn, 200, scrollable: listFinder);
      await tester.tap(availBtn);
      await tester.pumpAndSettle();

      final hoursBtn = find.byKey(const Key('setup_save_hours_btn'));
      await tester.scrollUntilVisible(hoursBtn, 200, scrollable: listFinder);
      await tester.tap(hoursBtn);
      await tester.pumpAndSettle();

      final areasBtn = find.byKey(const Key('setup_save_areas_btn'));
      await tester.scrollUntilVisible(areasBtn, 200, scrollable: listFinder);
      await tester.tap(areasBtn);
      await tester.pumpAndSettle();

      expect(
        recorded.any(
          (r) => r.method == 'PATCH' && r.url.path == '/api/v1/seller/profile',
        ),
        isTrue,
      );
      expect(
        recorded.any(
          (r) =>
              r.method == 'PATCH' &&
              r.url.path == '/api/v1/seller/availability',
        ),
        isTrue,
      );
      expect(
        recorded.any(
          (r) =>
              r.method == 'PUT' && r.url.path == '/api/v1/seller/opening-hours',
        ),
        isTrue,
      );
      expect(
        recorded.any(
          (r) =>
              r.method == 'PUT' && r.url.path == '/api/v1/seller/service-areas',
        ),
        isTrue,
      );
    });
  });
}
