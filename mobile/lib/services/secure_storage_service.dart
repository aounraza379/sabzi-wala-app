import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Abstraction over secure key-value storage.
///
/// Stores only session tokens, remembered email, and locale — never plaintext passwords.
abstract class SecureStorageService {
  Future<void> saveSessionTokens({
    required String accessToken,
    String? refreshToken,
  });

  Future<String?> readAccessToken();

  Future<String?> readRefreshToken();

  Future<void> clearSessionTokens();

  Future<void> saveRememberedEmail(String email);

  Future<String?> readRememberedEmail();

  Future<void> savePreferredLocale(String languageCode);

  Future<String?> readPreferredLocale();

  Future<void> saveThemeMode(String mode);

  Future<String?> readThemeMode();
}

/// Production implementation backed by `flutter_secure_storage`.
class FlutterSecureStorageService implements SecureStorageService {
  FlutterSecureStorageService({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  static const String _accessTokenKey = 'sw_access_token';
  static const String _refreshTokenKey = 'sw_refresh_token';
  static const String _rememberedEmailKey = 'sw_remembered_email';
  static const String _preferredLocaleKey = 'sw_preferred_locale';
  static const String _themeModeKey = 'sw_theme_mode';

  final FlutterSecureStorage _storage;

  @override
  Future<void> saveSessionTokens({
    required String accessToken,
    String? refreshToken,
  }) async {
    await _storage.write(key: _accessTokenKey, value: accessToken);
    if (refreshToken != null) {
      await _storage.write(key: _refreshTokenKey, value: refreshToken);
    }
  }

  @override
  Future<String?> readAccessToken() => _storage.read(key: _accessTokenKey);

  @override
  Future<String?> readRefreshToken() => _storage.read(key: _refreshTokenKey);

  @override
  Future<void> clearSessionTokens() async {
    await _storage.delete(key: _accessTokenKey);
    await _storage.delete(key: _refreshTokenKey);
  }

  @override
  Future<void> saveRememberedEmail(String email) =>
      _storage.write(key: _rememberedEmailKey, value: email.trim());

  @override
  Future<String?> readRememberedEmail() =>
      _storage.read(key: _rememberedEmailKey);

  @override
  Future<void> savePreferredLocale(String languageCode) =>
      _storage.write(key: _preferredLocaleKey, value: languageCode);

  @override
  Future<String?> readPreferredLocale() =>
      _storage.read(key: _preferredLocaleKey);

  @override
  Future<void> saveThemeMode(String mode) =>
      _storage.write(key: _themeModeKey, value: mode);

  @override
  Future<String?> readThemeMode() => _storage.read(key: _themeModeKey);
}

/// In-memory implementation for unit and widget tests (no platform channels).
class InMemorySecureStorageService implements SecureStorageService {
  final Map<String, String> data = <String, String>{};

  static const String _accessTokenKey = 'sw_access_token';
  static const String _refreshTokenKey = 'sw_refresh_token';
  static const String _rememberedEmailKey = 'sw_remembered_email';
  static const String _preferredLocaleKey = 'sw_preferred_locale';
  static const String _themeModeKey = 'sw_theme_mode';

  @override
  Future<void> saveSessionTokens({
    required String accessToken,
    String? refreshToken,
  }) async {
    data[_accessTokenKey] = accessToken;
    if (refreshToken != null) {
      data[_refreshTokenKey] = refreshToken;
    }
  }

  @override
  Future<String?> readAccessToken() async => data[_accessTokenKey];

  @override
  Future<String?> readRefreshToken() async => data[_refreshTokenKey];

  @override
  Future<void> clearSessionTokens() async {
    data.remove(_accessTokenKey);
    data.remove(_refreshTokenKey);
  }

  @override
  Future<void> saveRememberedEmail(String email) async {
    data[_rememberedEmailKey] = email.trim();
  }

  @override
  Future<String?> readRememberedEmail() async => data[_rememberedEmailKey];

  @override
  Future<void> savePreferredLocale(String languageCode) async {
    data[_preferredLocaleKey] = languageCode;
  }

  @override
  Future<String?> readPreferredLocale() async => data[_preferredLocaleKey];

  @override
  Future<void> saveThemeMode(String mode) async {
    data[_themeModeKey] = mode;
  }

  @override
  Future<String?> readThemeMode() async => data[_themeModeKey];
}
