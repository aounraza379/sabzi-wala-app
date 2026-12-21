import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';

import 'fakes.dart';

void main() {
  group('Mode switching & EN/UR localization', () {
    testWidgets('guest entry shows GuestShell and allows opening AuthScreen',
        (tester) async {
      final harness = TestHarness();
      await harness.appState.bootstrap();

      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('continue_as_guest_button')));
      await tester.pumpAndSettle();

      expect(harness.appState.mode, AppMode.guest);
      expect(find.text('Browse Sabzi Wala'), findsOneWidget);

      await tester.tap(find.byKey(const Key('guest_sign_in_button')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('auth_submit_button')), findsOneWidget);
    });

    testWidgets('Customer <-> Seller mode switch and EN -> UR RTL + profile sync',
        (tester) async {
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-user'),
      );
      await harness.appState.bootstrap();

      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      // Starts in Customer Mode with LTR English and clean AppBar (no "Customer Home" strip).
      expect(harness.appState.mode, AppMode.customer);
      expect(find.byKey(const Key('appbar_logo_image')), findsOneWidget);
      expect(find.byKey(const Key('appbar_seller_badge')), findsNothing);
      expect(find.text('Customer Home'), findsNothing);
      expect(find.textContaining('— Customer Mode'), findsNothing);
      expect(
        Directionality.of(
          tester.element(find.byKey(const Key('discovery_search_field'))),
        ),
        TextDirection.ltr,
      );

      // Open drawer and switch to Seller Mode.
      await tester.tap(find.byTooltip('Open navigation menu'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('drawer_seller_mode')));
      await tester.pumpAndSettle();

      expect(harness.appState.mode, AppMode.seller);
      expect(find.byKey(const Key('appbar_seller_badge')), findsOneWidget);
      expect(find.byKey(const Key('seller_status_none')), findsOneWidget);

      // Open drawer and switch language to Urdu (ur) -> RTL + profile PATCH.
      await tester.tap(find.byTooltip('Open navigation menu'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('drawer_lang_ur')));
      await tester.pumpAndSettle();

      expect(harness.appState.locale, const Locale('ur'));
      expect(
        Directionality.of(
          tester.element(find.byKey(const Key('seller_status_none'))),
        ),
        TextDirection.rtl,
      );
      expect(await harness.storage.readPreferredLocale(), 'ur');

      final profilePatches = harness.recordedRequests
          .where(
            (r) =>
                r.method == 'PATCH' && r.url.path == '/api/v1/account/profile',
          )
          .toList();
      expect(profilePatches.length, 1);
      expect(jsonDecode(profilePatches.first.body), {
        'preferred_language': 'ur',
      });
    });
  });
}
