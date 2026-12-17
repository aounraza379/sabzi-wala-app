import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../models/notification.dart';
import '../services/fcm_service.dart';

enum NotificationLinkTargetType {
  customerOrder,
  sellerOrder,
  unknown,
}

class ParsedNotificationLink {
  const ParsedNotificationLink({
    required this.type,
    this.orderId,
    this.complaintId,
  });

  final NotificationLinkTargetType type;
  final String? orderId;
  final String? complaintId;
}

/// State manager for bilingual notifications feed, unread badge count,
/// deep-link parsing, and FCM device token lifecycle.
class NotificationState extends ChangeNotifier {
  NotificationState({
    required this._apiClient,
    FcmService? fcmService,
    this._isAuthenticated = false,
  }) : _fcmService = fcmService ?? FcmService();

  final ApiClient _apiClient;
  final FcmService _fcmService;
  bool _isAuthenticated;

  String _activeTargetRole = 'customer';
  List<AppNotification> _items = const [];
  int _total = 0;
  int _unreadCount = 0;
  bool _hasMore = false;
  bool _isLoading = false;
  bool _isLoadingMore = false;
  String? _errorMessage;
  DeviceToken? _registeredDeviceToken;

  bool get isAuthenticated => _isAuthenticated;
  String get activeTargetRole => _activeTargetRole;
  List<AppNotification> get items => _items;
  int get total => _total;
  int get unreadCount => _unreadCount;
  bool get hasMore => _hasMore;
  bool get isLoading => _isLoading;
  bool get isLoadingMore => _isLoadingMore;
  String? get errorMessage => _errorMessage;
  DeviceToken? get registeredDeviceToken => _registeredDeviceToken;
  FcmService get fcmService => _fcmService;

  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  /// Parses `notification.deepLinkRoute` (with fallback to `notification.orderId`
  /// and `notification.targetRole`) into a typed navigation target.
  static ParsedNotificationLink parseDeepLink(AppNotification notification) {
    final route = notification.deepLinkRoute.trim();
    if (route.isNotEmpty) {
      final sellerComplaintMatch = RegExp(
        r'^/seller/orders/([^/]+)/complaints/([^/?#]+)',
      ).firstMatch(route);
      if (sellerComplaintMatch != null) {
        return ParsedNotificationLink(
          type: NotificationLinkTargetType.sellerOrder,
          orderId: sellerComplaintMatch.group(1),
          complaintId: sellerComplaintMatch.group(2),
        );
      }

      final sellerOrderMatch = RegExp(
        r'^/seller/orders/([^/?#]+)',
      ).firstMatch(route);
      if (sellerOrderMatch != null) {
        return ParsedNotificationLink(
          type: NotificationLinkTargetType.sellerOrder,
          orderId: sellerOrderMatch.group(1),
        );
      }

      final customerOrderMatch = RegExp(
        r'^/(?:customer/)?orders/([^/?#]+)',
      ).firstMatch(route);
      if (customerOrderMatch != null) {
        return ParsedNotificationLink(
          type: NotificationLinkTargetType.customerOrder,
          orderId: customerOrderMatch.group(1),
        );
      }
    }

    final fallbackOrderId = notification.orderId;
    if (fallbackOrderId != null && fallbackOrderId.isNotEmpty) {
      if (notification.targetRole == 'seller') {
        return ParsedNotificationLink(
          type: NotificationLinkTargetType.sellerOrder,
          orderId: fallbackOrderId,
        );
      }
      if (notification.targetRole == 'customer') {
        return ParsedNotificationLink(
          type: NotificationLinkTargetType.customerOrder,
          orderId: fallbackOrderId,
        );
      }
    }

    return const ParsedNotificationLink(
      type: NotificationLinkTargetType.unknown,
    );
  }

  void setAuthenticated(bool value) {
    if (_isAuthenticated == value) return;
    _isAuthenticated = value;
    if (!value) {
      _items = const [];
      _total = 0;
      _unreadCount = 0;
      _hasMore = false;
      _errorMessage = null;
      _registeredDeviceToken = null;
      _fcmService.reset();
    }
    notifyListeners();
  }

  /// Registers the FCM device token (best-effort) and loads initial notifications.
  Future<void> onSignedIn({String targetRole = 'customer'}) async {
    _isAuthenticated = true;
    if (targetRole == 'customer' || targetRole == 'seller') {
      _activeTargetRole = targetRole;
    }
    notifyListeners();

    try {
      _registeredDeviceToken = await _fcmService.registerToken(_apiClient);
    } catch (_) {
      // Do not fail sign-in flow if FCM token registration fails offline.
    }
    await loadNotifications(targetRole: _activeTargetRole, reset: true);
  }

  /// Deactivates the registered FCM device token before auth token is cleared.
  Future<void> deactivateDeviceTokenBeforeSignOut() async {
    await _fcmService.deactivateToken(_apiClient);
    _registeredDeviceToken = null;
  }

  /// Updates the active role filter (`customer` or `seller`) and refreshes.
  Future<void> setTargetRole(String role, {bool refresh = true}) async {
    if (role != 'customer' && role != 'seller') return;
    final changed = _activeTargetRole != role;
    _activeTargetRole = role;
    if (changed) {
      notifyListeners();
    }
    if (refresh && _isAuthenticated) {
      await loadNotifications(targetRole: _activeTargetRole, reset: true);
    }
  }

  /// Loads a page of notifications (`limit` clamped to `1..30`).
  Future<void> loadNotifications({
    String? targetRole,
    int limit = 30,
    bool reset = true,
  }) async {
    if (!_isAuthenticated) return;
    final role = targetRole ?? _activeTargetRole;
    final clampedLimit = limit.clamp(1, 30);

    if (reset) {
      _isLoading = true;
      _errorMessage = null;
    } else {
      if (!_hasMore || _isLoadingMore || _isLoading) return;
      _isLoadingMore = true;
    }
    notifyListeners();

    try {
      final page = await _apiClient.getNotifications(
        targetRole: role,
        limit: clampedLimit,
        offset: reset ? 0 : _items.length,
      );
      if (reset) {
        _items = page.items;
      } else {
        _items = [..._items, ...page.items];
      }
      _total = page.total;
      _unreadCount = page.unreadCount;
      _hasMore = page.hasMore;
    } on ApiError catch (err) {
      _errorMessage = err.message;
    } catch (err) {
      _errorMessage = err.toString();
    } finally {
      _isLoading = false;
      _isLoadingMore = false;
      notifyListeners();
    }
  }

  Future<void> loadMore({int limit = 30}) =>
      loadNotifications(limit: limit, reset: false);

  /// Marks a single notification as read and updates local unread count.
  Future<bool> markRead(String notificationId) async {
    try {
      final res = await _apiClient.markNotificationRead(notificationId);
      bool decremented = false;
      _items = _items.map((item) {
        if (item.id == notificationId) {
          if (!item.isRead) decremented = true;
          return item.copyWith(isRead: res.isRead, readAt: res.readAt);
        }
        return item;
      }).toList();
      if (decremented && _unreadCount > 0) {
        _unreadCount -= 1;
      }
      notifyListeners();
      return true;
    } on ApiError catch (err) {
      _errorMessage = err.message;
      notifyListeners();
      return false;
    } catch (err) {
      _errorMessage = err.toString();
      notifyListeners();
      return false;
    }
  }

  /// Marks all notifications for `targetRole` (defaulting to active role) as read.
  Future<bool> markAllRead({String? targetRole}) async {
    final role = targetRole ?? _activeTargetRole;
    try {
      final res = await _apiClient.markAllNotificationsRead(targetRole: role);
      _items = _items
          .map(
            (item) => item.targetRole == role
                ? item.copyWith(isRead: true, readAt: res.readAt)
                : item,
          )
          .toList();
      _unreadCount = 0;
      notifyListeners();
      return true;
    } on ApiError catch (err) {
      _errorMessage = err.message;
      notifyListeners();
      return false;
    } catch (err) {
      _errorMessage = err.toString();
      notifyListeners();
      return false;
    }
  }
}
