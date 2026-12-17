import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/core/api_error.dart';
import 'package:sabzi_wala/models/auth_me.dart';
import 'package:sabzi_wala/services/auth_service.dart';

import 'fakes.dart';

void main() {
  group('ApiError §2.2 parsing', () {
    test('parses canonical error envelope with details and request_id', () {
      const body = '''
      {
        "error": {
          "code": "MAX_OPEN_ORDERS_REACHED",
          "message": "You already have 3 open placed orders awaiting seller response.",
          "details": {
            "active_placed_count": 3,
            "max_allowed": 3
          },
          "request_id": "req_9f2a1234"
        }
      }
      ''';

      final err = ApiError.fromResponse(409, body);
      expect(err.statusCode, 409);
      expect(err.code, 'MAX_OPEN_ORDERS_REACHED');
      expect(
        err.message,
        'You already have 3 open placed orders awaiting seller response.',
      );
      expect(err.details['active_placed_count'], 3);
      expect(err.details['max_allowed'], 3);
      expect(err.requestId, 'req_9f2a1234');
    });

    test('identifies ACCOUNT_ANONYMIZED 403 error', () {
      const body = '''
      {
        "error": {
          "code": "ACCOUNT_ANONYMIZED",
          "message": "Account has been anonymized.",
          "details": {},
          "request_id": "req_anon_1"
        }
      }
      ''';

      final err = ApiError.fromResponse(403, body);
      expect(err.statusCode, 403);
      expect(err.isAnonymized, isTrue);
      expect(err.requestId, 'req_anon_1');
    });
  });

  group('ApiClient & AuthService', () {
    test('injects Bearer header and parses exact /auth/me JSON fields', () async {
      late http.Request captured;
      final client = ApiClient(
        baseUrl: 'https://api.sabziwala.test/',
        tokenProvider: () async => 'jwt-abc-123',
        httpClient: MockClient((request) async {
          captured = request;
          return http.Response(
            jsonEncode(
              buildAuthMeJson(
                roles: const ['customer', 'seller'],
                sellerStatus: 'VERIFIED_ACTIVE',
                sellerId: '22222222-2222-4222-8222-222222222222',
                preferredLanguage: 'ur',
                isRestricted: true,
                restrictionUntil: '2026-12-31T12:00:00Z',
              ),
            ),
            200,
          );
        }),
      );

      final me = await client.getAuthMe(sessionLogin: true);

      expect(captured.headers['Authorization'], 'Bearer jwt-abc-123');
      expect(captured.url.path, '/api/v1/auth/me');
      expect(captured.url.queryParameters['session_login'], 'true');
      expect(me.userId, '11111111-1111-4111-8111-111111111111');
      expect(me.fullName, 'Ali Hassan');
      expect(me.email, 'ali@example.com');
      expect(me.contactPhone, '+923001234567');
      expect(me.preferredLanguage, 'ur');
      expect(me.roles, ['customer', 'seller']);
      expect(me.sellerStatus, SellerStatus.verifiedActive);
      expect(me.sellerId, '22222222-2222-4222-8222-222222222222');
      expect(me.isRestricted, isTrue);
      expect(me.restrictionUntil, DateTime.utc(2026, 12, 31, 12, 0, 0));
      expect(me.isBanned, isFalse);
    });

    test('deduplicates session_login=true to fresh sign-in only', () async {
      final harness = TestHarness();

      // Fresh sign-in sends session_login=true once.
      await harness.authService.signIn(
        email: 'ali@example.com',
        password: 'secret-password',
      );

      // Subsequent re-fetch / restore sends session_login=false.
      await harness.authService.hydrateSession();
      await harness.authService.hydrateSession();

      final authMeCalls = harness.recordedRequests
          .where((r) => r.url.path == '/api/v1/auth/me')
          .toList();

      expect(authMeCalls.length, 3);
      expect(authMeCalls[0].url.queryParameters['session_login'], 'true');
      expect(authMeCalls[1].url.queryParameters['session_login'], 'false');
      expect(authMeCalls[2].url.queryParameters['session_login'], 'false');
    });

    test('session restore on startup sends session_login=false', () async {
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(
          accessToken: 'restored-jwt',
          refreshToken: 'restored-refresh',
          email: 'ali@example.com',
        ),
      );

      await harness.appState.bootstrap();

      final authMeCalls = harness.recordedRequests
          .where((r) => r.url.path == '/api/v1/auth/me')
          .toList();
      expect(authMeCalls.length, 1);
      expect(authMeCalls[0].url.queryParameters['session_login'], 'false');
    });

    test('sends PATCH /account/profile and POST /password-changed', () async {
      final harness = TestHarness(
        initialSession: const AuthSessionInfo(accessToken: 'jwt-1'),
      );

      await harness.apiClient.updateProfile(
        fullName: 'Ali Updated',
        preferredLanguage: 'ur',
      );
      await harness.apiClient.recordPasswordChanged();

      expect(harness.recordedRequests.length, 2);

      final patchReq = harness.recordedRequests[0];
      expect(patchReq.method, 'PATCH');
      expect(patchReq.url.path, '/api/v1/account/profile');
      expect(jsonDecode(patchReq.body), {
        'full_name': 'Ali Updated',
        'preferred_language': 'ur',
      });

      final postReq = harness.recordedRequests[1];
      expect(postReq.method, 'POST');
      expect(
        postReq.url.path,
        '/api/v1/account/security-events/password-changed',
      );
    });
  });
}
