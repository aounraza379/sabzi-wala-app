import 'dart:async';

import 'package:supabase_flutter/supabase_flutter.dart';

import '../core/api_client.dart';
import '../models/auth_me.dart';
import 'secure_storage_service.dart';

/// Minimal session metadata decoupled from Supabase SDK types for testability.
class AuthSessionInfo {
  const AuthSessionInfo({
    required this.accessToken,
    this.refreshToken,
    this.email,
  });

  final String accessToken;
  final String? refreshToken;
  final String? email;
}

/// Result of a sign-up attempt.
class AuthSignUpResult {
  const AuthSignUpResult({
    required this.hasActiveSession,
    this.session,
  });

  final bool hasActiveSession;
  final AuthSessionInfo? session;
}

/// Abstraction over Supabase Auth SDK so tests can run with an in-memory fake.
abstract class AuthGateway {
  AuthSessionInfo? get currentSession;

  Future<AuthSessionInfo> signInWithPassword({
    required String email,
    required String password,
  });

  Future<AuthSignUpResult> signUp({
    required String email,
    required String password,
    required String fullName,
  });

  Future<void> resetPasswordForEmail(String email);

  Future<void> signOut();
}

/// Production gateway backed by `supabase_flutter`.
class SupabaseAuthGateway implements AuthGateway {
  SupabaseAuthGateway(this._client);

  final SupabaseClient _client;

  AuthSessionInfo? _toSessionInfo(Session? session) {
    if (session == null) {
      return null;
    }
    return AuthSessionInfo(
      accessToken: session.accessToken,
      refreshToken: session.refreshToken,
      email: session.user.email,
    );
  }

  @override
  AuthSessionInfo? get currentSession =>
      _toSessionInfo(_client.auth.currentSession);

  @override
  Future<AuthSessionInfo> signInWithPassword({
    required String email,
    required String password,
  }) async {
    final response = await _client.auth.signInWithPassword(
      email: email.trim(),
      password: password,
    );
    final info = _toSessionInfo(response.session);
    if (info == null) {
      throw const AuthException('Sign-in did not return an active session.');
    }
    return info;
  }

  @override
  Future<AuthSignUpResult> signUp({
    required String email,
    required String password,
    required String fullName,
  }) async {
    final response = await _client.auth.signUp(
      email: email.trim(),
      password: password,
      data: <String, dynamic>{'full_name': fullName.trim()},
    );
    final info = _toSessionInfo(response.session);
    return AuthSignUpResult(hasActiveSession: info != null, session: info);
  }

  @override
  Future<void> resetPasswordForEmail(String email) {
    return _client.auth.resetPasswordForEmail(email.trim());
  }

  @override
  Future<void> signOut() => _client.auth.signOut();
}

/// Coordinates authentication, secure token/email persistence, and `/auth/me` hydration.
class AuthService {
  AuthService({
    required this._gateway,
    required this._storage,
    required this._apiClient,
  });

  final AuthGateway _gateway;
  final SecureStorageService _storage;
  final ApiClient _apiClient;

  bool _pendingFreshLogin = false;
  String? _sessionLoginSentForToken;

  AuthSessionInfo? get currentSession => _gateway.currentSession;

  /// Returns the current access token from the gateway, or null if signed out.
  Future<String?> getAccessToken() async {
    final session = _gateway.currentSession;
    if (session != null && session.accessToken.isNotEmpty) {
      return session.accessToken;
    }
    return _storage.readAccessToken();
  }

  /// Signs in with email/password, saves remembered email & tokens (never password),
  /// and hydrates `/api/v1/auth/me?session_login=true` once.
  Future<AuthMe> signIn({
    required String email,
    required String password,
  }) async {
    final trimmedEmail = email.trim();
    final session = await _gateway.signInWithPassword(
      email: trimmedEmail,
      password: password,
    );
    await _storage.saveRememberedEmail(trimmedEmail);
    await _storage.saveSessionTokens(
      accessToken: session.accessToken,
      refreshToken: session.refreshToken,
    );

    _pendingFreshLogin = true;
    _sessionLoginSentForToken = null;
    return hydrateSession();
  }

  /// Registers a new user via Supabase Auth.
  /// If email confirmation is disabled and a session is immediately returned,
  /// persists tokens and hydrates `/auth/me?session_login=true`.
  Future<AuthSignUpResult> signUp({
    required String email,
    required String password,
    required String fullName,
  }) async {
    final trimmedEmail = email.trim();
    final result = await _gateway.signUp(
      email: trimmedEmail,
      password: password,
      fullName: fullName.trim(),
    );
    await _storage.saveRememberedEmail(trimmedEmail);
    if (result.session != null) {
      await _storage.saveSessionTokens(
        accessToken: result.session!.accessToken,
        refreshToken: result.session!.refreshToken,
      );
      _pendingFreshLogin = true;
      _sessionLoginSentForToken = null;
    }
    return result;
  }

  Future<void> resetPassword(String email) async {
    await _gateway.resetPasswordForEmail(email.trim());
  }

  /// Hydrates `/api/v1/auth/me`.
  ///
  /// Deduplicates `session_login=true` so only a fresh sign-in sends
  /// `session_login=true`, while session restore / token refresh / re-fetch
  /// sends `session_login=false`.
  Future<AuthMe> hydrateSession() async {
    final token = await getAccessToken();
    final shouldSendSessionLogin = _pendingFreshLogin &&
        token != null &&
        _sessionLoginSentForToken != token;

    _pendingFreshLogin = false;
    if (shouldSendSessionLogin) {
      _sessionLoginSentForToken = token;
    }

    return _apiClient.getAuthMe(sessionLogin: shouldSendSessionLogin);
  }

  Future<void> signOut() async {
    _pendingFreshLogin = false;
    _sessionLoginSentForToken = null;
    await _gateway.signOut();
    await _storage.clearSessionTokens();
  }

  Future<String?> readRememberedEmail() => _storage.readRememberedEmail();
}
