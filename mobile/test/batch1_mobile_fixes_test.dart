import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/core/api_error.dart';
import 'package:sabzi_wala/core/validators.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/screens/customer/checkout_screen.dart';
import 'package:sabzi_wala/screens/customer/compare_screen.dart';
import 'package:sabzi_wala/screens/customer/discovery_screen.dart';
import 'package:sabzi_wala/screens/seller_onboarding_screen.dart';
import 'package:sabzi_wala/screens/seller_order_detail_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/customer_state.dart';
import 'package:sabzi_wala/state/seller_state.dart';

import 'fakes.dart';

http.Response _json(Object body, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Widget _wrapWithProviders({
  required Widget child,
  required AppState appState,
  CustomerState? customerState,
  SellerState? sellerState,
}) {
  return MultiProvider(
    providers: [
      ChangeNotifierProvider<AppState>.value(value: appState),
      if (customerState != null)
        ChangeNotifierProvider<CustomerState>.value(value: customerState),
      if (sellerState != null)
        ChangeNotifierProvider<SellerState>.value(value: sellerState),
    ],
    child: MaterialApp(
      locale: const Locale('en'),
      supportedLocales: const [Locale('en'), Locale('ur')],
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: child,
    ),
  );
}

Map<String, dynamic> _sellerOrderDetailJson({
  required String id,
  required String deliveryStatus,
}) =>
    {
      'id': id,
      'order_number': 'SW-2026-1001',
      'customer_id': 'cust-1',
      'customer_name': 'Bilal',
      'seller_id': 'seller-1',
      'city_id': 'city-1',
      'order_status': 'PREPARING',
      'payment_status': 'COD_PENDING',
      'delivery_status': deliveryStatus,
      'fulfilment_type': 'DELIVERY',
      'schedule_type': 'IMMEDIATE',
      'unavailable_pref': 'ASK_ME_FIRST',
      'contact_phone': '+923001234567',
      'phone_masked': false,
      'items_subtotal_pkr': '200.00',
      'delivery_fee_pkr': '50.00',
      'platform_fee_pkr': '10.00',
      'commission_rate_bps': 500,
      'commission_amount_pkr': '10.00',
      'total_cod_due_pkr': '260.00',
      'complaint_open': false,
      'created_at': '2026-12-19T10:00:00Z',
      'updated_at': '2026-12-19T10:05:00Z',
      'items': const [],
      'stock_movements': const [],
      'status_history': const [],
      'active_proposals': const [],
    };

void main() {
  group('Batch 1 — Validators & ApiError.friendlyMessage', () {
    test('PK phone validator accepts 03XXXXXXXXX and +923XXXXXXXXX and rejects invalid numbers', () {
      expect(isValidPkPhone('03001234567'), isTrue);
      expect(isValidPkPhone('+923001234567'), isTrue);
      expect(isValidPkPhone('0300123456'), isFalse);
      expect(isValidPkPhone('04001234567'), isFalse);
      expect(isValidPkPhone('abc12345678'), isFalse);

      expect(validatePkPhone('03001234567'), isNull);
      expect(validatePkPhone('+923001234567'), isNull);
      expect(validatePkPhone('12345'), kInvalidPkPhoneMessage);
      expect(validatePkPhone('', allowEmpty: true), isNull);
    });

    test('PK phone input formatters strip non-phone characters and limit length to 13', () {
      const oldValue = TextEditingValue(text: '');
      TextEditingValue current = const TextEditingValue(
        text: '+92300-abc-123456789',
        selection: TextSelection.collapsed(offset: 20),
      );
      for (final f in pkPhoneInputFormatters) {
        current = f.formatEditUpdate(oldValue, current);
      }
      expect(current.text, '+923001234567');
      expect(current.text.length, 13);
    });

    test('ApiError.friendlyMessage parses Pydantic details.errors list and falls back to message', () {
      final err = ApiError.fromJson(422, {
        'error': {
          'code': 'VALIDATION_ERROR',
          'message': 'Request validation failed.',
          'details': {
            'errors': [
              {
                'loc': ['body', 'shop_address'],
                'msg': 'String should have at least 5 characters',
              },
              {
                'loc': ['body', 'contact_phone'],
                'msg': 'Value error, Invalid Pakistan mobile number',
              },
            ],
          },
        },
      });
      expect(
        err.friendlyMessage,
        'Shop Address: String should have at least 5 characters\nContact Phone: Invalid Pakistan mobile number',
      );

      final fallback = ApiError.fromJson(400, {
        'error': {
          'code': 'BAD_REQUEST',
          'message': 'Plain error message.',
        },
      });
      expect(fallback.friendlyMessage, 'Plain error message.');
    });
  });

  group('Batch 1 — Default Mode on Sign-In / Bootstrap', () {
    test('seller account defaults to AppMode.seller while customer-only defaults to AppMode.customer', () async {
      final sellerHarness = TestHarness(
        handler: (req) async {
          if (req.url.path == '/api/v1/auth/me') {
            return _json(buildAuthMeJson(
              roles: const ['customer', 'seller'],
              sellerStatus: 'VERIFIED_ACTIVE',
              sellerId: 's-1',
            ));
          }
          return _json({});
        },
      );
      await sellerHarness.appState.signIn(
        email: 'seller@example.com',
        password: 'Password123!',
      );
      expect(sellerHarness.appState.mode, AppMode.seller);

      final pendingHarness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-pending'),
        handler: (req) async {
          if (req.url.path == '/api/v1/auth/me') {
            return _json(buildAuthMeJson(
              roles: const ['customer'],
              sellerStatus: 'PENDING_VERIFICATION',
            ));
          }
          return _json({});
        },
      );
      await pendingHarness.appState.bootstrap();
      expect(pendingHarness.appState.mode, AppMode.seller);

      final customerHarness = TestHarness(
        handler: (req) async {
          if (req.url.path == '/api/v1/auth/me') {
            return _json(buildAuthMeJson(
              roles: const ['customer'],
              sellerStatus: 'NONE',
            ));
          }
          return _json({});
        },
      );
      await customerHarness.appState.signIn(
        email: 'cust@example.com',
        password: 'Password123!',
      );
      expect(customerHarness.appState.mode, AppMode.customer);
    });
  });

  group('Batch 1 — Discovery & Compare DELIVERY Area Guard', () {
    testWidgets('DELIVERY hides All Areas & City-wide, auto-selects area, and CompareScreen falls back to first area', (tester) async {
      final compareRequests = <Uri>[];
      final harness = TestHarness(
        handler: (req) async {
          if (req.url.path == '/api/v1/cities') {
            return _json({
              'items': [
                {
                  'id': 'city-1',
                  'slug': 'faisalabad',
                  'name_en': 'Faisalabad',
                  'name_ur': 'فیصل آباد',
                  'timezone': 'Asia/Karachi',
                  'center_lat': 31.4504,
                  'center_lng': 73.1350,
                },
              ],
            });
          }
          if (req.url.path == '/api/v1/cities/city-1/areas') {
            return _json({
              'items': [
                {
                  'id': 'area-1',
                  'city_id': 'city-1',
                  'name_en': 'D-Ground',
                  'name_ur': 'ڈی گراؤنڈ',
                  'centroid_lat': 31.41,
                  'centroid_lng': 73.11,
                },
                {
                  'id': 'area-2',
                  'city_id': 'city-1',
                  'name_en': 'Peoples Colony',
                  'name_ur': 'پیپلز کالونی',
                  'centroid_lat': 31.42,
                  'centroid_lng': 73.12,
                },
              ],
            });
          }
          if (req.url.path == '/api/v1/discovery/shops') {
            return _json({'items': const [], 'total': 0});
          }
          if (req.url.path == '/api/v1/discovery/global-products/gp-1/compare') {
            compareRequests.add(req.url);
            return _json({
              'global_product': {
                'id': 'gp-1',
                'canonical_name_en': 'Potato',
                'canonical_name_ur': 'آلو',
                'default_unit_type': 'kg',
              },
              'items': const [],
            });
          }
          return _json({});
        },
      );

      final customerState = CustomerState(apiClient: harness.apiClient);
      await tester.pumpWidget(
        _wrapWithProviders(
          appState: harness.appState,
          customerState: customerState,
          child: const Scaffold(body: DiscoveryScreen()),
        ),
      );
      await tester.pumpAndSettle();

      // Default is DELIVERY: city-wide chip is hidden, area-1 selected
      expect(customerState.fulfilmentType, 'DELIVERY');
      expect(find.byKey(const Key('city_wide_toggle')), findsNothing);
      expect(customerState.selectedArea?.id, 'area-1');

      // Switch to PICKUP: city-wide chip appears, All Areas can be selected
      await tester.tap(find.byKey(const Key('fulfilment_pickup')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('city_wide_toggle')), findsOneWidget);
      await customerState.selectArea(null);
      await customerState.setCityWide(true);
      await tester.pumpAndSettle();
      expect(customerState.selectedArea, isNull);
      expect(customerState.cityWide, isTrue);

      // Switch back to DELIVERY: cityWide resets to false and area auto-selects areas.first
      await tester.tap(find.byKey(const Key('fulfilment_delivery')));
      await tester.pumpAndSettle();
      expect(customerState.cityWide, isFalse);
      expect(customerState.selectedArea?.id, 'area-1');
      expect(find.byKey(const Key('city_wide_toggle')), findsNothing);

      // CompareScreen passes non-null area_id & city_wide=false in DELIVERY
      await tester.pumpWidget(
        _wrapWithProviders(
          appState: harness.appState,
          customerState: customerState,
          child: const CompareScreen(globalProductId: 'gp-1'),
        ),
      );
      await tester.pumpAndSettle();
      expect(compareRequests.length, 1);
      expect(compareRequests.first.queryParameters['area_id'], 'area-1');
      expect(compareRequests.first.queryParameters['city_wide'], 'false');
    });
  });

  group('Batch 1 — Address Create / Edit / Delete & Error SnackBar', () {
    testWidgets('CheckoutScreen creates, edits, deletes addresses and shows SnackBar on error', (tester) async {
      bool failNextCreate = true;
      final addresses = <Map<String, dynamic>>[];

      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
        handler: (req) async {
          if (req.url.path == '/api/v1/auth/me') {
            return _json(buildAuthMeJson());
          }
          if (req.url.path == '/api/v1/cities') {
            return _json({
              'items': [
                {
                  'id': 'city-1',
                  'slug': 'faisalabad',
                  'name_en': 'Faisalabad',
                  'name_ur': 'فیصل آباد',
                  'timezone': 'Asia/Karachi',
                  'center_lat': 31.4504,
                  'center_lng': 73.1350,
                },
              ],
            });
          }
          if (req.url.path == '/api/v1/cities/city-1/areas') {
            return _json({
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
          if (req.url.path == '/api/v1/discovery/shops') {
            return _json({'items': const []});
          }
          if (req.url.path == '/api/v1/cart') {
            return _json({'items': const []});
          }
          if (req.method == 'GET' && req.url.path == '/api/v1/account/addresses') {
            return _json({'items': addresses});
          }
          if (req.method == 'POST' && req.url.path == '/api/v1/account/addresses') {
            if (failNextCreate) {
              failNextCreate = false;
              return _json({
                'error': {
                  'code': 'VALIDATION_ERROR',
                  'message': 'Request validation failed.',
                  'details': {
                    'errors': [
                      {
                        'loc': ['body', 'street_address'],
                        'msg': 'Street address too short',
                      },
                    ],
                  },
                },
              }, 422);
            }
            final body = jsonDecode(req.body) as Map<String, dynamic>;
            final item = {
              'id': 'addr-1',
              'user_id': 'u-1',
              'city_id': body['city_id'],
              'area_id': body['area_id'],
              'area_name_en': 'D-Ground',
              'label': body['label'],
              'street_address': body['street_address'],
              'landmark': body['landmark'],
              'lat': body['lat'],
              'lng': body['lng'],
              'is_default': true,
              'created_at': '2026-12-19T10:00:00Z',
            };
            addresses.add(item);
            return _json(item, 201);
          }
          if (req.method == 'PATCH' && req.url.path == '/api/v1/account/addresses/addr-1') {
            final body = jsonDecode(req.body) as Map<String, dynamic>;
            addresses[0]['label'] = body['label'] ?? addresses[0]['label'];
            addresses[0]['street_address'] =
                body['street_address'] ?? addresses[0]['street_address'];
            return _json(addresses[0]);
          }
          if (req.method == 'DELETE' && req.url.path == '/api/v1/account/addresses/addr-1') {
            addresses.clear();
            return _json({'id': 'addr-1', 'deleted': true});
          }
          return _json({});
        },
      );

      await harness.appState.bootstrap();
      final customerState = CustomerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      await tester.pumpWidget(
        _wrapWithProviders(
          appState: harness.appState,
          customerState: customerState,
          child: const CheckoutScreen(),
        ),
      );
      await tester.pumpAndSettle();

      // Open Add Address dialog -> verify renamed landmark label + city/area dropdowns
      await tester.tap(find.byKey(const Key('add_address_button')));
      await tester.pumpAndSettle();
      expect(find.text('Nearby Famous Place (Optional)'), findsOneWidget);
      expect(find.byKey(const Key('address_city_dropdown')), findsOneWidget);
      expect(find.byKey(const Key('address_area_dropdown')), findsOneWidget);

      await tester.enterText(
        find.byKey(const Key('address_street_field')),
        'House 10, Street 2',
      );
      await tester.tap(find.byKey(const Key('save_address_button')));
      await tester.pumpAndSettle();

      // First attempt returns 422 -> SnackBar shows friendly error message!
      expect(find.text('Street Address: Street address too short'), findsOneWidget);

      // Second attempt succeeds
      await tester.tap(find.byKey(const Key('add_address_button')));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const Key('address_street_field')),
        'House 10, Street 2, D-Ground',
      );
      await tester.tap(find.byKey(const Key('save_address_button')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('address_radio_addr-1')), findsOneWidget);
      expect(find.text('House 10, Street 2, D-Ground'), findsOneWidget);

      // Edit address
      await tester.tap(find.byKey(const Key('edit_address_addr-1')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('address_label_field')), 'Office');
      await tester.tap(find.byKey(const Key('save_address_button')));
      await tester.pumpAndSettle();
      expect(find.text('Office'), findsOneWidget);

      // Delete address
      await tester.tap(find.byKey(const Key('delete_address_addr-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm_delete_address_btn')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('address_radio_addr-1')), findsNothing);
    });
  });

  group('Batch 1 — Seller Onboarding UX & Dispatch Revised ETA', () {
    testWidgets('SellerOnboardingScreen defaults to SHOPFRONT_PHOTO, has no lat/lng fields, shows thumbnail & friendly label', (tester) async {
      Map<String, dynamic>? submittedBody;
      final mockHttp = MockClient((req) async {
        if (req.url.path == '/api/v1/cities') {
          return _json({
            'items': [
              {
                'id': 'city-1',
                'slug': 'faisalabad',
                'name_en': 'Faisalabad',
                'name_ur': 'فیصل آباد',
                'timezone': 'Asia/Karachi',
                'center_lat': 31.4504,
                'center_lng': 73.1350,
              },
            ],
          });
        }
        if (req.url.path == '/api/v1/cities/city-1/areas') {
          return _json({
            'items': [
              {
                'id': 'area-1',
                'city_id': 'city-1',
                'name_en': 'D-Ground',
                'name_ur': 'ڈی گراؤنڈ',
                'centroid_lat': 31.4123,
                'centroid_lng': 73.1145,
              },
            ],
          });
        }
        if (req.url.path == '/api/v1/seller/onboarding/upload-url') {
          return _json({
            'bucket': 'verification-docs',
            'storage_path': 'u-1/secret-doc-path.jpg',
            'upload_url': 'https://storage.test/upload',
            'expires_in_seconds': 600,
          });
        }
        if (req.url.path == '/api/v1/seller/onboarding') {
          submittedBody = jsonDecode(req.body) as Map<String, dynamic>;
          return _json({'seller_id': 's-1', 'verification_status': 'PENDING_VERIFICATION'}, 201);
        }
        if (req.url.path == '/api/v1/auth/me') {
          return _json(buildAuthMeJson(sellerStatus: 'PENDING_VERIFICATION'));
        }
        return _json({});
      });

      final apiClient = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        httpClient: mockHttp,
        tokenProvider: () async => 'jwt-1',
        signedUrlUploader: (_, _, _) async {},
      );
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
      );
      final sellerState = SellerState(apiClient: apiClient, isAuthenticated: true);

      await tester.pumpWidget(
        _wrapWithProviders(
          appState: harness.appState,
          sellerState: sellerState,
          child: Scaffold(
            body: SellerOnboardingScreen(
              docPicker: (docType) async => const PickedDocBytes(
                bytes: [1, 2, 3, 4],
                mimeType: 'image/jpeg',
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // No raw lat/lng fields
      expect(find.byKey(const Key('onboarding_lat')), findsNothing);
      expect(find.byKey(const Key('onboarding_lng')), findsNothing);

      // Default doc type label is Shop Photo (Recommended)
      expect(find.text('Shop Photo (Recommended)'), findsOneWidget);

      // Upload doc -> renders thumbnail + friendly label, NOT raw storage path
      await tester.scrollUntilVisible(
        find.byKey(const Key('upload_doc_btn')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.tap(find.byKey(const Key('upload_doc_btn')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('uploaded_doc_thumb_0')), findsOneWidget);
      expect(find.textContaining('secret-doc-path.jpg'), findsNothing);
      expect(sellerState.uploadedDocs.first.docType, 'SHOPFRONT_PHOTO');
      expect(sellerState.uploadedDocs.first.previewBytes, isNotNull);
      // previewBytes excluded from toJson()
      expect(sellerState.uploadedDocs.first.toJson().containsKey('previewBytes'), isFalse);

      // Scroll back up, fill form, verify lat/lng auto-filled from selected area
      await tester.scrollUntilVisible(
        find.byKey(const Key('onboarding_city_dropdown')),
        -300,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.tap(find.byKey(const Key('onboarding_city_dropdown')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Faisalabad').last);
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('onboarding_area_dropdown')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('D-Ground').last);
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('onboarding_shop_name_en')), 'Ali Fresh');
      await tester.enterText(find.byKey(const Key('onboarding_shop_name_ur')), 'علی فریش');
      await tester.enterText(find.byKey(const Key('onboarding_owner_name')), 'Ali');
      await tester.enterText(find.byKey(const Key('onboarding_contact_phone')), '03001234567');
      await tester.enterText(find.byKey(const Key('onboarding_shop_address')), 'Shop 5, Main Market D-Ground');

      await tester.scrollUntilVisible(
        find.byKey(const Key('onboarding_submit_btn')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.tap(find.byKey(const Key('onboarding_submit_btn')));
      await tester.pumpAndSettle();

      expect(submittedBody, isNotNull);
      expect(submittedBody!['lat'], 31.4123);
      expect(submittedBody!['lng'], 73.1145);
    });

    testWidgets('Normal dispatch omits revised_eta_minutes; MISSED_SLOT_REVISED_ETA shows field and sends it', (tester) async {
      final dispatchBodies = <Map<String, dynamic>>[];
      String currentDeliveryStatus = 'PENDING';

      final harness = TestHarness(
        handler: (req) async {
          if (req.method == 'GET' && req.url.path == '/api/v1/seller/orders/ord-1') {
            return _json(_sellerOrderDetailJson(
              id: 'ord-1',
              deliveryStatus: currentDeliveryStatus,
            ));
          }
          if (req.method == 'POST' && req.url.path == '/api/v1/seller/orders/ord-1/dispatch') {
            dispatchBodies.add(jsonDecode(req.body) as Map<String, dynamic>);
            return _json(_sellerOrderDetailJson(
              id: 'ord-1',
              deliveryStatus: 'OUT_FOR_DELIVERY',
            ));
          }
          return _json({});
        },
      );

      final sellerState = SellerState(
        apiClient: harness.apiClient,
        isAuthenticated: true,
      );

      // 1. Normal PREPARING order (deliveryStatus = PENDING)
      await tester.pumpWidget(
        _wrapWithProviders(
          appState: harness.appState,
          sellerState: sellerState,
          child: const SellerOrderDetailScreen(orderId: 'ord-1'),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('order_dispatch_btn')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('dispatch_eta_field')), findsNothing);
      await tester.tap(find.byKey(const Key('dispatch_confirm_btn')));
      await tester.pumpAndSettle();

      expect(dispatchBodies.length, 1);
      expect(dispatchBodies[0].containsKey('revised_eta_minutes'), isFalse);

      // 2. MISSED_SLOT_REVISED_ETA order
      currentDeliveryStatus = 'MISSED_SLOT_REVISED_ETA';
      await sellerState.loadOrderDetail('ord-1');
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('order_dispatch_btn')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('dispatch_eta_field')), findsOneWidget);
      await tester.enterText(find.byKey(const Key('dispatch_eta_field')), '25');
      await tester.tap(find.byKey(const Key('dispatch_confirm_btn')));
      await tester.pumpAndSettle();

      expect(dispatchBodies.length, 2);
      expect(dispatchBodies[1]['revised_eta_minutes'], 25);
    });
  });

  group('Batch 1 — Profile Screen & Help/Support Dialog from Drawer', () {
    testWidgets('HomeShell drawer opens ProfileScreen (updates profile) and Help & Support dialog', (tester) async {
      Map<String, dynamic>? capturedProfilePatch;
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-cust'),
        handler: (req) async {
          if (req.url.path == '/api/v1/auth/me') {
            return _json(buildAuthMeJson(
              fullName: 'Ali Hassan',
              contactPhone: '03001234567',
              roles: const ['customer'],
            ));
          }
          if (req.method == 'PATCH' && req.url.path == '/api/v1/account/profile') {
            capturedProfilePatch = jsonDecode(req.body) as Map<String, dynamic>;
            return _json({
              'user_id': '11111111-1111-4111-8111-111111111111',
              'full_name': capturedProfilePatch!['full_name'],
              'email': 'ali@example.com',
              'contact_phone': capturedProfilePatch!['contact_phone'],
              'preferred_language': 'en',
            });
          }
          if (req.url.path == '/api/v1/account/addresses') {
            return _json({'items': const []});
          }
          if (req.url.path == '/api/v1/cities') {
            return _json({'items': const []});
          }
          if (req.url.path == '/api/v1/notifications') {
            return _json({'items': const [], 'total': 0, 'unread_count': 0});
          }
          if (req.url.path == '/api/v1/cart') {
            return _json({'items': const []});
          }
          return _json({});
        },
      );

      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await harness.appState.bootstrap();
      await tester.pumpAndSettle();

      // Open drawer -> tap My Profile
      await tester.tap(find.byTooltip('Open navigation menu'));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const Key('drawer_profile')),
        100,
        scrollable: find.descendant(
          of: find.byType(Drawer),
          matching: find.byType(Scrollable),
        ),
      );
      await tester.tap(find.byKey(const Key('drawer_profile')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('profile_full_name_field')), findsOneWidget);
      await tester.enterText(
        find.byKey(const Key('profile_full_name_field')),
        'Ali Raza',
      );
      await tester.enterText(
        find.byKey(const Key('profile_contact_phone_field')),
        '03017654321',
      );
      await tester.tap(find.byKey(const Key('profile_save_btn')));
      await tester.pumpAndSettle();

      expect(capturedProfilePatch, {
        'full_name': 'Ali Raza',
        'contact_phone': '03017654321',
      });
      expect(harness.appState.authMe?.fullName, 'Ali Raza');
      expect(harness.appState.authMe?.contactPhone, '03017654321');
      expect(find.text('Profile updated.'), findsOneWidget);

      // Go back -> open drawer -> Help & Support dialog
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Open navigation menu'));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const Key('drawer_help_support')),
        100,
        scrollable: find.descendant(
          of: find.byType(Drawer),
          matching: find.byType(Scrollable),
        ),
      );
      await tester.tap(find.byKey(const Key('drawer_help_support')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('help_support_dialog')), findsOneWidget);
      expect(find.text('How do I pay for my order?'), findsOneWidget);
      expect(find.textContaining('support@sabziwala.pk'), findsOneWidget);
      await tester.tap(find.byKey(const Key('help_support_close_btn')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('help_support_dialog')), findsNothing);
    });
  });
}
