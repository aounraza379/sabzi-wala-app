import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'app.dart';
import 'core/api_client.dart';
import 'core/config.dart';
import 'services/auth_service.dart';
import 'services/secure_storage_service.dart';
import 'state/app_state.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final storage = FlutterSecureStorageService();

  late final AuthGateway gateway;
  if (AppConfig.isSupabaseConfigured) {
    await Supabase.initialize(
      url: AppConfig.supabaseUrl,
      publishableKey: AppConfig.supabaseAnonKey,
    );
    gateway = SupabaseAuthGateway(Supabase.instance.client);
  } else {
    gateway = _UnconfiguredAuthGateway();
  }

  final apiClient = ApiClient(
    baseUrl: AppConfig.apiBaseUrl,
    tokenProvider: () async {
      final session = gateway.currentSession;
      if (session != null && session.accessToken.isNotEmpty) {
        return session.accessToken;
      }
      return storage.readAccessToken();
    },
  );

  final authService = AuthService(
    gateway: gateway,
    storage: storage,
    apiClient: apiClient,
  );

  final appState = AppState(
    authService: authService,
    storage: storage,
    apiClient: apiClient,
  );

  runApp(SabziWalaApp(appState: appState));
  await appState.bootstrap();
}

class _UnconfiguredAuthGateway implements AuthGateway {
  @override
  AuthSessionInfo? get currentSession => null;

  @override
  Future<AuthSessionInfo> signInWithPassword({
    required String email,
    required String password,
  }) {
    throw StateError(
      'Supabase is not configured. Pass --dart-define=SUPABASE_URL and '
      '--dart-define=SUPABASE_ANON_KEY.',
    );
  }

  @override
  Future<AuthSignUpResult> signUp({
    required String email,
    required String password,
    required String fullName,
  }) {
    throw StateError(
      'Supabase is not configured. Pass --dart-define=SUPABASE_URL and '
      '--dart-define=SUPABASE_ANON_KEY.',
    );
  }

  @override
  Future<void> resetPasswordForEmail(String email) {
    throw StateError(
      'Supabase is not configured. Pass --dart-define=SUPABASE_URL and '
      '--dart-define=SUPABASE_ANON_KEY.',
    );
  }

  @override
  Future<void> signOut() async {}
}
