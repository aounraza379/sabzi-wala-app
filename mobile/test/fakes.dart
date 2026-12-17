import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/services/secure_storage_service.dart';
import 'package:sabzi_wala/state/app_state.dart';

class FakeAuthGateway implements AuthGateway {
  FakeAuthGateway({AuthSessionInfo? initialSession})
      : _currentSession = initialSession;

  AuthSessionInfo? _currentSession;
  String? lastSignInEmail;
  String? lastSignUpEmail;
  String? lastResetEmail;
  int signOutCount = 0;

  @override
  AuthSessionInfo? get currentSession => _currentSession;

  @override
  Future<AuthSessionInfo> signInWithPassword({
    required String email,
    required String password,
  }) async {
    lastSignInEmail = email;
    _currentSession = AuthSessionInfo(
      accessToken: 'jwt-fresh-token',
      refreshToken: 'refresh-fresh-token',
      email: email,
    );
    return _currentSession!;
  }

  @override
  Future<AuthSignUpResult> signUp({
    required String email,
    required String password,
    required String fullName,
  }) async {
    lastSignUpEmail = email;
    return const AuthSignUpResult(hasActiveSession: false);
  }

  @override
  Future<void> resetPasswordForEmail(String email) async {
    lastResetEmail = email;
  }

  @override
  Future<void> signOut() async {
    signOutCount += 1;
    _currentSession = null;
  }
}

Map<String, dynamic> buildAuthMeJson({
  String userId = '11111111-1111-4111-8111-111111111111',
  String? fullName = 'Ali Hassan',
  String? email = 'ali@example.com',
  String? contactPhone = '+923001234567',
  String preferredLanguage = 'en',
  List<String> roles = const ['customer'],
  String sellerStatus = 'NONE',
  String? sellerId,
  bool isRestricted = false,
  String? restrictionUntil,
  bool isBanned = false,
}) {
  return <String, dynamic>{
    'user_id': userId,
    'full_name': fullName,
    'email': email,
    'contact_phone': contactPhone,
    'preferred_language': preferredLanguage,
    'roles': roles,
    'seller_status': sellerStatus,
    'seller_id': sellerId,
    'is_restricted': isRestricted,
    'restriction_until': restrictionUntil,
    'is_banned': isBanned,
  };
}

class TestHarness {
  TestHarness({
    AuthSessionInfo? initialSession,
    Future<http.Response> Function(http.Request request)? handler,
  })  : storage = InMemorySecureStorageService(),
        gateway = FakeAuthGateway(initialSession: initialSession) {
    final mockHttp = MockClient((request) async {
      recordedRequests.add(request);
      if (handler != null) {
        return handler(request);
      }
      if (request.url.path == '/api/v1/auth/me') {
        return http.Response(jsonEncode(buildAuthMeJson()), 200);
      }
      if (request.url.path == '/api/v1/account/profile') {
        return http.Response(jsonEncode({'ok': true}), 200);
      }
      return http.Response('{}', 200);
    });

    apiClient = ApiClient(
      baseUrl: 'https://api.sabziwala.test',
      httpClient: mockHttp,
      tokenProvider: () async =>
          gateway.currentSession?.accessToken ??
          await storage.readAccessToken(),
    );

    authService = AuthService(
      gateway: gateway,
      storage: storage,
      apiClient: apiClient,
    );

    appState = AppState(
      authService: authService,
      storage: storage,
      apiClient: apiClient,
    );
  }

  final InMemorySecureStorageService storage;
  final FakeAuthGateway gateway;
  final List<http.Request> recordedRequests = <http.Request>[];
  late final ApiClient apiClient;
  late final AuthService authService;
  late final AppState appState;
}
