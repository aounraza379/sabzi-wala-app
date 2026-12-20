import 'package:flutter/material.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../models/auth_me.dart';
import '../services/auth_service.dart';
import '../services/secure_storage_service.dart';

export '../models/auth_me.dart';

enum AppMode { guest, customer, seller }

/// Root application state managing auth session, mode switching, gating, and locale.
class AppState extends ChangeNotifier {
  AppState({
    required this._authService,
    required this._storage,
    required this._apiClient,
  });

  final AuthService _authService;
  final SecureStorageService _storage;
  final ApiClient _apiClient;

  ApiClient get apiClient => _apiClient;
  Future<void> Function()? onSignedIn;
  Future<void> Function()? onBeforeSignOut;
  VoidCallback? onSignedOut;

  AppMode _mode = AppMode.guest;
  AuthMe? _authMe;
  Locale _locale = const Locale('en');
  ThemeMode _themeMode = ThemeMode.system;
  bool _isBootstrapping = false;
  bool _isBusy = false;
  bool _isAnonymized = false;
  bool _showAuthScreen = true;
  String? _rememberedEmail;
  String? _errorMessage;

  AppMode get mode => _mode;
  AuthMe? get authMe => _authMe;
  Locale get locale => _locale;
  ThemeMode get themeMode => _themeMode;
  bool get isBootstrapping => _isBootstrapping;
  bool get isBusy => _isBusy;
  bool get isAuthenticated => _authMe != null && !_isAnonymized;
  bool get isAnonymized => _isAnonymized;
  bool get showAuthScreen => _showAuthScreen;
  String? get rememberedEmail => _rememberedEmail;
  String? get errorMessage => _errorMessage;

  bool get isBanned => _authMe?.isBanned ?? false;
  bool get isRestricted => _authMe?.isRestricted ?? false;
  bool get isAdminOnly => _authMe?.isAdminOnly ?? false;
  bool get isLockedOut => isBanned || isAnonymized || isAdminOnly;
  SellerStatus get sellerStatus => _authMe?.sellerStatus ?? SellerStatus.none;

  bool get canSwitchCustomerSeller => isAuthenticated && !isLockedOut;

  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  /// Restores saved locale, remembered email, and existing session on app startup.
  Future<void> bootstrap() async {
    _isBootstrapping = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final savedLocale = await _storage.readPreferredLocale();
      if (savedLocale == 'en' || savedLocale == 'ur') {
        _locale = Locale(savedLocale!);
      }
      final savedTheme = await _storage.readThemeMode();
      if (savedTheme == 'light') {
        _themeMode = ThemeMode.light;
      } else if (savedTheme == 'dark') {
        _themeMode = ThemeMode.dark;
      } else {
        _themeMode = ThemeMode.system;
      }
      _rememberedEmail = await _authService.readRememberedEmail();

      final token = await _authService.getAccessToken();
      if (token != null && token.isNotEmpty) {
        await _hydrateAndApply(fromFreshLogin: false);
      }
    } finally {
      _isBootstrapping = false;
      notifyListeners();
    }
  }

  AppMode _defaultModeFor(AuthMe me) {
    if (me.roles.contains('seller') || me.sellerStatus != SellerStatus.none) {
      return AppMode.seller;
    }
    return AppMode.customer;
  }

  Future<void> _hydrateAndApply({required bool fromFreshLogin}) async {
    try {
      final me = await _authService.hydrateSession();
      _authMe = me;
      _isAnonymized = false;
      _showAuthScreen = false;

      if (me.preferredLanguage == 'en' || me.preferredLanguage == 'ur') {
        _locale = Locale(me.preferredLanguage);
        await _storage.savePreferredLocale(me.preferredLanguage);
      }

      if (!isLockedOut && _mode == AppMode.guest) {
        _mode = _defaultModeFor(me);
      }
      if (!isLockedOut) {
        await onSignedIn?.call();
      }
    } on ApiError catch (err) {
      if (err.isAnonymized) {
        _authMe = null;
        _isAnonymized = true;
        _showAuthScreen = false;
      } else if (err.isUnauthenticated) {
        await _authService.signOut();
        _authMe = null;
        _isAnonymized = false;
        _mode = AppMode.guest;
        _showAuthScreen = true;
        onSignedOut?.call();
      } else if (fromFreshLogin) {
        _errorMessage = err.friendlyMessage;
        rethrow;
      } else {
        _errorMessage = err.friendlyMessage;
      }
    }
  }

  Future<bool> signIn({
    required String email,
    required String password,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final me = await _authService.signIn(email: email, password: password);
      _authMe = me;
      _isAnonymized = false;
      _rememberedEmail = email.trim();
      _showAuthScreen = false;

      if (me.preferredLanguage == 'en' || me.preferredLanguage == 'ur') {
        _locale = Locale(me.preferredLanguage);
        await _storage.savePreferredLocale(me.preferredLanguage);
      }

      _mode = isLockedOut ? AppMode.customer : _defaultModeFor(me);
      if (!isLockedOut) {
        await onSignedIn?.call();
      }
      return true;
    } on ApiError catch (err) {
      if (err.isAnonymized) {
        _authMe = null;
        _isAnonymized = true;
        _showAuthScreen = false;
        return false;
      }
      _errorMessage = err.friendlyMessage;
      return false;
    } catch (err) {
      _errorMessage = err.toString();
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Returns `true` if a session was immediately created, or `false` if
  /// email confirmation is required before signing in.
  Future<bool> signUp({
    required String email,
    required String password,
    required String fullName,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final result = await _authService.signUp(
        email: email,
        password: password,
        fullName: fullName,
      );
      _rememberedEmail = email.trim();
      if (result.hasActiveSession) {
        await _hydrateAndApply(fromFreshLogin: true);
        return true;
      }
      return false;
    } on ApiError catch (err) {
      _errorMessage = err.message;
      return false;
    } catch (err) {
      _errorMessage = err.toString();
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> resetPassword(String email) async {
    _isBusy = true;
    _errorMessage = null;
    notifyListeners();

    try {
      await _authService.resetPassword(email);
      return true;
    } on ApiError catch (err) {
      _errorMessage = err.message;
      return false;
    } catch (err) {
      _errorMessage = err.toString();
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Re-fetches `/api/v1/auth/me` with `session_login=false`.
  Future<void> refreshProfile() async {
    if (!isAuthenticated && !_isAnonymized) {
      return;
    }
    await _hydrateAndApply(fromFreshLogin: false);
    notifyListeners();
  }

  /// Updates the signed-in user's full name and/or contact phone via
  /// `PATCH /api/v1/account/profile` and updates local `_authMe`.
  Future<bool> updateProfile({
    String? fullName,
    String? contactPhone,
  }) async {
    if (!isAuthenticated || isLockedOut) {
      return false;
    }
    _isBusy = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final res = await _apiClient.updateProfile(
        fullName: fullName,
        contactPhone: contactPhone,
      );
      final current = _authMe;
      if (current != null) {
        _authMe = AuthMe(
          userId: current.userId,
          fullName: (res['full_name'] as String?) ?? fullName ?? current.fullName,
          email: (res['email'] as String?) ?? current.email,
          contactPhone: (res['contact_phone'] as String?) ??
              contactPhone ??
              current.contactPhone,
          preferredLanguage:
              (res['preferred_language'] as String?) ?? current.preferredLanguage,
          roles: current.roles,
          sellerStatus: current.sellerStatus,
          sellerId: current.sellerId,
          isRestricted: current.isRestricted,
          restrictionUntil: current.restrictionUntil,
          isBanned: current.isBanned,
        );
      }
      return true;
    } on ApiError catch (err) {
      _errorMessage = err.friendlyMessage;
      return false;
    } catch (err) {
      _errorMessage = err.toString();
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  void continueAsGuest() {
    _mode = AppMode.guest;
    _showAuthScreen = false;
    _errorMessage = null;
    notifyListeners();
  }

  void openAuthScreen() {
    _showAuthScreen = true;
    _errorMessage = null;
    notifyListeners();
  }

  void switchMode(AppMode target) {
    if (target == AppMode.guest) {
      _mode = AppMode.guest;
      notifyListeners();
      return;
    }
    if (!canSwitchCustomerSeller) {
      return;
    }
    if (_mode != target) {
      _mode = target;
      notifyListeners();
    }
  }

  /// Updates the active locale (`en` or `ur`), persists locally, and syncs
  /// `preferred_language` to the backend when signed in.
  Future<void> setLocale(Locale newLocale) async {
    if (newLocale.languageCode != 'en' && newLocale.languageCode != 'ur') {
      return;
    }
    _locale = newLocale;
    await _storage.savePreferredLocale(newLocale.languageCode);
    notifyListeners();

    if (isAuthenticated && !isLockedOut) {
      try {
        await _apiClient.updateProfile(
          preferredLanguage: newLocale.languageCode,
        );
      } catch (_) {
        // Keep local language change even if profile sync fails offline.
      }
    }
  }

  /// Updates the active theme mode (`system`, `light`, or `dark`) and persists
  /// the selection locally.
  Future<void> setThemeMode(ThemeMode mode) async {
    if (_themeMode == mode) {
      return;
    }
    _themeMode = mode;
    final raw = switch (mode) {
      ThemeMode.light => 'light',
      ThemeMode.dark => 'dark',
      ThemeMode.system => 'system',
    };
    await _storage.saveThemeMode(raw);
    notifyListeners();
  }

  Future<void> signOut() async {
    _isBusy = true;
    notifyListeners();
    try {
      try {
        await onBeforeSignOut?.call();
      } catch (_) {
        // Never block sign-out if pre-signout cleanup fails.
      }
      await _authService.signOut();
      _authMe = null;
      _isAnonymized = false;
      _mode = AppMode.guest;
      _showAuthScreen = true;
      _errorMessage = null;
      _rememberedEmail = await _authService.readRememberedEmail();
      onSignedOut?.call();
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }
}
