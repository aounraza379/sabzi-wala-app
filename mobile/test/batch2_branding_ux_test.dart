import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/l10n/app_localizations_en.dart';
import 'package:sabzi_wala/l10n/app_localizations_ur.dart';
import 'package:sabzi_wala/screens/seller_catalogue_screen.dart';
import 'package:sabzi_wala/screens/seller_setup_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/seller_state.dart';
import 'package:sabzi_wala/widgets/produce_image.dart';
import 'package:sabzi_wala/widgets/status_labels.dart';

import 'fakes.dart';

http.Response _jsonResponse(Object body, [int status = 200]) {
  return http.Response(
    jsonEncode(body),
    status,
    headers: const {'content-type': 'application/json; charset=utf-8'},
  );
}

Map<String, dynamic> _listingJson({
  required String id,
  required String titleEn,
  required String stockMode,
  String? stockQty,
  bool sellerIsAvailable = true,
}) {
  return {
    'id': id,
    'seller_id': 'seller-1',
    'global_product_id': null,
    'acknowledged_global_version': null,
    'global_current_version': null,
    'has_newer_global_version': false,
    'seller_category_id': 'cat-1',
    'marketplace_category_id': null,
    'title_en': titleEn,
    'title_ur': titleEn,
    'price_pkr': '120.00',
    'unit_type': 'kg',
    'custom_unit_label': null,
    'stock_mode': stockMode,
    'stock_qty': stockQty,
    'seller_is_available': sellerIsAvailable,
    'effective_is_available': sellerIsAvailable,
    'moderation_status': 'APPROVED',
    'created_at': '2026-12-17T00:00:00Z',
    'updated_at': '2026-12-17T00:00:00Z',
  };
}

void main() {
  group('Batch 2 — Branding, Splash, Auth Redesign & Plain-English UX', () {
    testWidgets(
      'Splash screen renders logo-only over branded background and never shows "Loading your session..."',
      (tester) async {
        final gate = Completer<http.Response>();
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-boot'),
          handler: (_) => gate.future,
        );

        await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
        final bootFuture = harness.appState.bootstrap();
        await tester.pump();

        expect(harness.appState.isBootstrapping, isTrue);
        expect(find.byKey(const Key('brand_splash_screen')), findsOneWidget);
        expect(find.byKey(const Key('splash_logo_image')), findsOneWidget);
        final logoWidget = tester.widget<Image>(
          find.byKey(const Key('splash_logo_image')),
        );
        expect((logoWidget.image as AssetImage).assetName, kLogoAssetPath);
        expect(find.text('Loading your session...'), findsNothing);

        gate.complete(_jsonResponse(buildAuthMeJson()));
        await bootFuture;
        await tester.pumpAndSettle();
      },
    );

    testWidgets(
      'AuthScreen displays branded tagline and toggles password visibility',
      (tester) async {
        final harness = TestHarness();
        await harness.appState.bootstrap();

        await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('auth_logo_image')), findsOneWidget);
        final logoImage = tester.widget<Image>(
          find.byKey(const Key('auth_logo_image')),
        );
        expect(logoImage.width, 88);
        expect(logoImage.height, 88);
        expect(find.text('Sabzi Wala'), findsNothing);
        expect(find.text('Fresh Vegetables from Local Shops'), findsOneWidget);

        EditableText passwordEditable() {
          final editableFinder = find.descendant(
            of: find.byKey(const Key('password_field')),
            matching: find.byType(EditableText),
          );
          return tester.widget<EditableText>(editableFinder);
        }

        // Obscured by default
        expect(passwordEditable().obscureText, isTrue);

        // Tap eye icon -> visible
        await tester.tap(find.byKey(const Key('password_visibility_toggle')));
        await tester.pump();
        expect(passwordEditable().obscureText, isFalse);

        // Tap eye icon again -> obscured
        await tester.tap(find.byKey(const Key('password_visibility_toggle')));
        await tester.pump();
        expect(passwordEditable().obscureText, isTrue);
      },
    );

    test('resolveProduceAssetPath maps EN & UR keywords and falls back', () {
      expect(
        resolveProduceAssetPath(titleEn: 'Fresh Potato'),
        'assets/images/veg_potato.jpg',
      );
      expect(
        resolveProduceAssetPath(titleUr: 'تازہ آلو'),
        'assets/images/veg_potato.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Red Onion'),
        'assets/images/veg_onion.jpg',
      );
      expect(
        resolveProduceAssetPath(titleUr: 'پیاز'),
        'assets/images/veg_onion.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Desi Tomato'),
        'assets/images/veg_tomato.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Green Spinach'),
        'assets/images/veg_spinach.jpg',
      );
      expect(
        resolveProduceAssetPath(titleUr: 'پالک'),
        'assets/images/veg_spinach.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Sweet Carrot'),
        'assets/images/veg_carrot.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Fresh Okra / Bhindi'),
        'assets/images/veg_okra.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Green Cabbage'),
        'assets/images/veg_cabbage.jpg',
      );
      expect(
        resolveProduceAssetPath(titleEn: 'Dragon Fruit'),
        'assets/images/veg_default.jpg',
      );
    });

    testWidgets('ProduceImage renders matched local AssetImage widget',
        (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Row(
              children: [
                ProduceImage(titleEn: 'Potato'),
                ProduceImage(titleUr: 'پالک'),
                ProduceImage(titleEn: 'Mystery Veg'),
              ],
            ),
          ),
        ),
      );
      await tester.pump();

      final images = tester.widgetList<Image>(find.byType(Image)).toList();
      expect(images.length, 3);
      expect((images[0].image as AssetImage).assetName,
          'assets/images/veg_potato.jpg');
      expect((images[1].image as AssetImage).assetName,
          'assets/images/veg_spinach.jpg');
      expect((images[2].image as AssetImage).assetName,
          'assets/images/veg_default.jpg');
    });

    test('friendlyShopStatusLabel maps backend enums to plain EN & UR labels',
        () {
      final en = AppLocalizationsEn();
      final ur = AppLocalizationsUr();

      expect(friendlyShopStatusLabel('OUTSIDE_OPENING_HOURS', en), 'Closed');
      expect(
        friendlyShopStatusLabel('MANUAL_CLOSED', en),
        'Temporarily Closed',
      );
      expect(
        friendlyShopStatusLabel('SELLER_UNAVAILABLE', en),
        'Temporarily Closed',
      );
      expect(friendlyShopStatusLabel('OPEN', en), 'Open');
      expect(
        friendlyShopStatusLabel('VACATION_MODE_ACTIVE', en),
        'Vacation Mode Active',
      );

      expect(friendlyShopStatusLabel('OUTSIDE_OPENING_HOURS', ur), 'بند ہے');
      expect(
        friendlyShopStatusLabel('MANUAL_CLOSED', ur),
        'عارضی طور پر بند',
      );
    });

    testWidgets(
      'SellerCatalogueScreen shows plain-English stock labels & allows blank Urdu name',
      (tester) async {
        Map<String, dynamic>? createdPayload;
        final harness = TestHarness(
          handler: (request) async {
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
                    titleEn: 'Fresh Potatoes',
                    stockMode: 'NUMERICAL',
                    stockQty: '50.000',
                  ),
                  _listingJson(
                    id: 'l-tog-in',
                    titleEn: 'Spinach Bundle',
                    stockMode: 'TOGGLE',
                    sellerIsAvailable: true,
                  ),
                  _listingJson(
                    id: 'l-tog-out',
                    titleEn: 'Fresh Okra',
                    stockMode: 'TOGGLE',
                    sellerIsAvailable: false,
                  ),
                ],
              });
            }
            if (request.url.path == '/api/v1/seller/listings' &&
                request.method == 'POST') {
              createdPayload =
                  jsonDecode(request.body) as Map<String, dynamic>;
              return _jsonResponse(
                {
                  'listing': _listingJson(
                    id: 'l-new',
                    titleEn: createdPayload!['title_en'] as String,
                    stockMode: createdPayload!['stock_mode'] as String,
                    stockQty: createdPayload!['stock_qty']?.toString(),
                  ),
                  'warnings': const [],
                },
                201,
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

        // Friendly stock summaries instead of raw NUMERICAL (50) / TOGGLE.
        expect(find.textContaining('50 kg left'), findsOneWidget);
        expect(find.textContaining('In Stock'), findsOneWidget);
        expect(find.textContaining('Out of Stock'), findsOneWidget);
        expect(find.textContaining('NUMERICAL'), findsNothing);
        expect(find.textContaining('TOGGLE'), findsNothing);

        // Open Add Listing dialog.
        await tester.tap(find.byKey(const Key('add_listing_btn')));
        await tester.pumpAndSettle();

        // Friendly field labels & stock mode dropdown label.
        expect(find.text('Item Name'), findsOneWidget);
        expect(find.text('Urdu Name (Optional)'), findsOneWidget);
        expect(find.text('Count Stock (e.g. 50 kg)'), findsOneWidget);

        // Open dropdown to verify both friendly labels exist.
        await tester.tap(find.byKey(const Key('listing_stock_mode_dropdown')));
        await tester.pumpAndSettle();
        expect(find.text('Count Stock (e.g. 50 kg)'), findsWidgets);
        expect(find.text('Just Available / Out of Stock'), findsWidgets);

        // Select 'Just Available / Out of Stock' (underlying value 'TOGGLE').
        await tester.tap(find.text('Just Available / Out of Stock').last);
        await tester.pumpAndSettle();

        // Enter Item Name + Price, leave Urdu Name BLANK.
        await tester.enterText(
          find.byKey(const Key('listing_title_en_field')),
          'Red Carrots',
        );
        await tester.enterText(
          find.byKey(const Key('listing_price_field')),
          '150',
        );
        await tester.tap(find.byKey(const Key('listing_dialog_save_btn')));
        await tester.pumpAndSettle();

        expect(createdPayload, isNotNull);
        expect(createdPayload!['title_en'], 'Red Carrots');
        // Blank Urdu name automatically falls back to English title.
        expect(createdPayload!['title_ur'], 'Red Carrots');
        expect(createdPayload!['stock_mode'], 'TOGGLE');
      },
    );

    testWidgets(
      'Theme defaults to system, switches Light/Dark in Profile, persists, and updates backgrounds',
      (tester) async {
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-theme'),
          handler: (request) async {
            if (request.url.path == '/api/v1/auth/me') {
              return _jsonResponse(buildAuthMeJson());
            }
            if (request.url.path == '/api/v1/account/addresses') {
              return _jsonResponse({'items': []});
            }
            if (request.url.path == '/api/v1/cities') {
              return _jsonResponse({'items': []});
            }
            if (request.url.path == '/api/v1/discovery/shops') {
              return _jsonResponse({'items': []});
            }
            if (request.url.path == '/api/v1/notifications') {
              return _jsonResponse({'items': [], 'unread_count': 0});
            }
            return _jsonResponse({'items': []});
          },
        );
        await harness.appState.bootstrap();

        // Defaults to ThemeMode.system
        expect(harness.appState.themeMode, ThemeMode.system);

        await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
        await tester.pumpAndSettle();

        // Inner HomeShell uses subtle blurred BrandBackground
        expect(find.byKey(const Key('brand_bg_subtle_image')), findsOneWidget);
        expect(find.byType(BackdropFilter), findsAtLeastNWidgets(1));

        // Open drawer -> My Profile -> switch to Dark -> switch to Light
        final scaffoldState = tester.firstState<ScaffoldState>(
          find.byType(Scaffold),
        );
        scaffoldState.openDrawer();
        await tester.pumpAndSettle();

        await tester.tap(find.byKey(const Key('drawer_profile')));
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('profile_theme_selector')), findsOneWidget);

        await tester.tap(find.text('Dark'));
        await tester.pumpAndSettle();
        expect(harness.appState.themeMode, ThemeMode.dark);
        expect(await harness.storage.readThemeMode(), 'dark');

        final darkBg = tester.widget<Image>(
          find.byKey(const Key('brand_bg_subtle_image')).last,
        );
        expect((darkBg.image as AssetImage).assetName, kBgDarkAssetPath);

        await tester.tap(find.text('Light'));
        await tester.pumpAndSettle();
        expect(harness.appState.themeMode, ThemeMode.light);
        expect(await harness.storage.readThemeMode(), 'light');

        final lightBg = tester.widget<Image>(
          find.byKey(const Key('brand_bg_subtle_image')).last,
        );
        expect((lightBg.image as AssetImage).assetName, kBgLightAssetPath);
      },
    );

    testWidgets(
      'AuthScreen renders crisp full-bleed background matching Light/Dark mode',
      (tester) async {
        final harness = TestHarness();
        await harness.appState.bootstrap();
        await harness.appState.setThemeMode(ThemeMode.light);

        await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
        await tester.pumpAndSettle();

        final lightAuthBg = tester.widget<Image>(
          find.byKey(const Key('brand_bg_crisp_image')),
        );
        expect((lightAuthBg.image as AssetImage).assetName, kBgLightAssetPath);

        await harness.appState.setThemeMode(ThemeMode.dark);
        await tester.pumpAndSettle();

        final darkAuthBg = tester.widget<Image>(
          find.byKey(const Key('brand_bg_crisp_image')),
        );
        expect((darkAuthBg.image as AssetImage).assetName, kBgDarkAssetPath);
      },
    );

    testWidgets(
      'SellerSetupScreen uploads shop photo via signed URL and removes it cleanly',
      (tester) async {
        String? savedImagePath;
        String? uploadedUrl;
        final mockHttp = MockClient((request) async {
          if (request.url.path == '/api/v1/seller/profile' &&
              request.method == 'GET') {
            return _jsonResponse({
              'seller_id': 'seller-1',
              'user_id': 'user-1',
              'city_id': 'city-1',
              'area_id': 'area-1',
              'shop_name_en': 'Green Mart',
              'shop_name_ur': 'گرین مارٹ',
              'verification_status': 'VERIFIED_ACTIVE',
              'pickup_enabled': true,
              'delivery_enabled': true,
              'default_delivery_fee_pkr': '50.00',
              'rating_count': 0,
              'rating_sum': 0,
              'shop_image_path': savedImagePath,
              'shop_image_url': savedImagePath == null
                  ? null
                  : 'https://mock.supabase.local/storage/v1/object/public/shop-images/$savedImagePath',
              'availability': {'is_manually_open': true},
              'opening_hours': const [],
              'service_areas': const [],
              'created_at': '2026-12-17T00:00:00Z',
              'updated_at': '2026-12-17T00:00:00Z',
            });
          }
          if (request.url.path == '/api/v1/cities/city-1/areas') {
            return _jsonResponse({'city_id': 'city-1', 'items': const []});
          }
          if (request.url.path == '/api/v1/seller/profile/image-upload-url' &&
              request.method == 'POST') {
            return _jsonResponse({
              'bucket': 'shop-images',
              'storage_path': 'shops/user-1/photo-1.jpg',
              'upload_url':
                  'https://mock.supabase.local/storage/v1/object/upload/sign/shop-images/shops/user-1/photo-1.jpg',
              'token': 'tok',
              'expires_in_seconds': 300,
            });
          }
          if (request.url.path == '/api/v1/seller/profile' &&
              request.method == 'PATCH') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            if (body.containsKey('shop_image_path')) {
              savedImagePath = body['shop_image_path'] as String?;
            }
            return _jsonResponse({
              'seller_id': 'seller-1',
              'shop_name_en': 'Green Mart',
              'shop_name_ur': 'گرین مارٹ',
              'pickup_enabled': true,
              'delivery_enabled': true,
              'default_delivery_fee_pkr': '50.00',
              'shop_image_path': savedImagePath,
              'shop_image_url': savedImagePath == null
                  ? null
                  : 'https://mock.supabase.local/storage/v1/object/public/shop-images/$savedImagePath',
              'updated_at': '2026-12-17T00:01:00Z',
            });
          }
          return _jsonResponse({});
        });

        final apiClient = ApiClient(
          baseUrl: 'https://api.sabziwala.test',
          httpClient: mockHttp,
          tokenProvider: () async => 'jwt-seller',
          signedUrlUploader: (url, bytes, mimeType) async {
            uploadedUrl = url;
          },
        );

        final sellerState = SellerState(
          apiClient: apiClient,
          isAuthenticated: true,
        );

        await tester.pumpWidget(
          ChangeNotifierProvider<SellerState>.value(
            value: sellerState,
            child: MaterialApp(
              localizationsDelegates: const [
                AppLocalizations.delegate,
                GlobalMaterialLocalizations.delegate,
                GlobalWidgetsLocalizations.delegate,
                GlobalCupertinoLocalizations.delegate,
              ],
              supportedLocales: const [Locale('en'), Locale('ur')],
              home: Scaffold(
                body: SellerSetupScreen(
                  shopImagePicker: (_) async => PickedShopImage(
                    bytes: Uint8List.fromList([1, 2, 3, 4]),
                    mimeType: 'image/jpeg',
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.byKey(const Key('setup_shop_photo_card')), findsOneWidget);
        expect(find.byKey(const Key('setup_shop_photo_remove_btn')), findsNothing);

        // Tap Gallery button -> uploads & saves
        await tester.tap(find.byKey(const Key('setup_shop_photo_gallery_btn')));
        await tester.pumpAndSettle();

        expect(uploadedUrl, contains('shops/user-1/photo-1.jpg'));
        expect(savedImagePath, 'shops/user-1/photo-1.jpg');
        expect(
          find.byKey(const Key('setup_shop_photo_remove_btn')),
          findsOneWidget,
        );

        // Tap Remove Photo -> PATCHes shop_image_path: null
        await tester.tap(find.byKey(const Key('setup_shop_photo_remove_btn')));
        await tester.pumpAndSettle();

        expect(savedImagePath, isNull);
        expect(find.byKey(const Key('setup_shop_photo_remove_btn')), findsNothing);
      },
    );
  });
}
