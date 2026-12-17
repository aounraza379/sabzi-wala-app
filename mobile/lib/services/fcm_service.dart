import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import '../models/notification.dart';

typedef FcmTokenProvider = Future<String?> Function();

Future<String?> _noopTokenProvider() async => null;

String _defaultPlatformTag() {
  if (kIsWeb) return 'web';
  if (defaultTargetPlatform == TargetPlatform.iOS) return 'ios';
  return 'android';
}

/// Injectable FCM token registration/deactivation service.
///
/// Uses a no-op token provider by default so unit/widget tests and Windows
/// desktop builds require no live Firebase SDK or `pubspec.yaml` changes.
class FcmService {
  FcmService({
    FcmTokenProvider? tokenProvider,
    String? platform,
  })  : _tokenProvider = tokenProvider ?? _noopTokenProvider,
        _platform = platform ?? _defaultPlatformTag();

  final FcmTokenProvider _tokenProvider;
  final String _platform;

  String? _activeTokenId;

  String get platform => _platform;
  String? get activeTokenId => _activeTokenId;

  /// Requests the device FCM token and upserts it on the backend.
  Future<DeviceToken?> registerToken(ApiClient apiClient) async {
    final token = (await _tokenProvider())?.trim();
    if (token == null || token.length < 10) {
      return null;
    }
    final registered = await apiClient.upsertDeviceToken(
      fcmToken: token,
      platform: _platform,
    );
    _activeTokenId = registered.id;
    return registered;
  }

  /// Deactivates the currently registered device token on sign-out.
  Future<bool> deactivateToken(ApiClient apiClient) async {
    final tokenId = _activeTokenId;
    if (tokenId == null || tokenId.isEmpty) {
      return false;
    }
    try {
      await apiClient.deleteDeviceToken(tokenId);
      _activeTokenId = null;
      return true;
    } catch (_) {
      _activeTokenId = null;
      return false;
    }
  }

  void reset() {
    _activeTokenId = null;
  }
}
