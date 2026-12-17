import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:sabzi_wala/app.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/state/app_state.dart';

import 'fakes.dart';

void main() {
  group('Auth persistence & gating', () {
    testWidgets('remembers email and never stores plaintext password',
        (tester) async {
      final harness = TestHarness();
      await harness.appState.bootstrap();

      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const Key('email_field')),
        'buyer@example.com',
      );
      await tester.enterText(
        find.byKey(const Key('password_field')),
        'SuperSecret123!',
      );
      await tester.tap(find.byKey(const Key('auth_submit_button')));
      await tester.pumpAndSettle();

      // Email and tokens saved; zero plaintext passwords anywhere in storage.
      expect(await harness.storage.readRememberedEmail(), 'buyer@example.com');
      expect(
        harness.storage.data.values.any((v) => v.contains('SuperSecret123!')),
        isFalse,
      );

      // Sign out and verify AuthScreen pre-fills remembered email.
      await harness.appState.signOut();
      await tester.pumpAndSettle();

      final emailField = tester.widget<TextFormField>(
        find.byKey(const Key('email_field')),
      );
      expect(emailField.controller?.text, 'buyer@example.com');
    });

    testWidgets('403 ACCOUNT_ANONYMIZED locks out user', (tester) async {
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-anon'),
        handler: (request) async {
          return http.Response(
            jsonEncode({
              'error': {
                'code': 'ACCOUNT_ANONYMIZED',
                'message': 'Account anonymized.',
                'details': {},
                'request_id': 'req_anon',
              },
            }),
            403,
          );
        },
      );

      await harness.appState.bootstrap();
      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      expect(harness.appState.isAnonymized, isTrue);
      expect(find.byKey(const Key('lockout_anonymized')), findsOneWidget);
    });

    testWidgets('is_banned=true locks out user', (tester) async {
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-banned'),
        handler: (request) async => http.Response(
          jsonEncode(buildAuthMeJson(isBanned: true)),
          200,
        ),
      );

      await harness.appState.bootstrap();
      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      expect(harness.appState.isBanned, isTrue);
      expect(find.byKey(const Key('lockout_banned')), findsOneWidget);
    });

    testWidgets('is_restricted=true shows restriction banner', (tester) async {
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-restricted'),
        handler: (request) async => http.Response(
          jsonEncode(
            buildAuthMeJson(
              isRestricted: true,
              restrictionUntil: '2026-12-31T12:00:00Z',
            ),
          ),
          200,
        ),
      );

      await harness.appState.bootstrap();
      await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
      await tester.pumpAndSettle();

      expect(harness.appState.isRestricted, isTrue);
      expect(find.byKey(const Key('restricted_banner')), findsOneWidget);
    });

    testWidgets('admin-only accounts are blocked from mobile app',
        (tester) async {
      for (final adminRole in ['operational_admin', 'super_admin']) {
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-admin'),
          handler: (request) async => http.Response(
            jsonEncode(buildAuthMeJson(roles: [adminRole])),
            200,
          ),
        );

        await harness.appState.bootstrap();
        await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
        await tester.pumpAndSettle();

        expect(harness.appState.isAdminOnly, isTrue);
        expect(find.byKey(const Key('lockout_admin_only')), findsOneWidget);
        expect(find.textContaining('Admin Web Dashboard'), findsWidgets);
      }
    });

    testWidgets('renders all seller_status states in Seller Mode',
        (tester) async {
      final expectedKeys = <String, Key>{
        'NONE': const Key('seller_status_none'),
        'PENDING_VERIFICATION': const Key('seller_status_pending'),
        'ON_HOLD': const Key('seller_status_on_hold'),
        'SUSPENDED': const Key('seller_status_suspended'),
        'VERIFIED_ACTIVE': const Key('seller_status_verified_active'),
      };

      for (final entry in expectedKeys.entries) {
        final harness = TestHarness(
          initialSession: const AuthSessionInfo(accessToken: 'jwt-seller'),
          handler: (request) async => http.Response(
            jsonEncode(
              buildAuthMeJson(
                roles: const ['customer', 'seller'],
                sellerStatus: entry.key,
              ),
            ),
            200,
          ),
        );

        await harness.appState.bootstrap();
        harness.appState.switchMode(AppMode.seller);

        await tester.pumpWidget(SabziWalaApp(appState: harness.appState));
        await tester.pumpAndSettle();

        expect(
          find.byKey(entry.value),
          findsOneWidget,
          reason: 'Expected widget for seller_status=${entry.key}',
        );
      }
    });
  });
}
