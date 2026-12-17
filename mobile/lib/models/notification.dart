import 'json_helpers.dart';

class AppNotification {
  const AppNotification({
    required this.id,
    required this.userId,
    required this.targetRole,
    this.orderId,
    required this.titleEn,
    required this.titleUr,
    required this.bodyEn,
    required this.bodyUr,
    required this.deepLinkRoute,
    required this.isRead,
    this.readAt,
    required this.createdAt,
  });

  final String id;
  final String userId;
  final String targetRole;
  final String? orderId;
  final String titleEn;
  final String titleUr;
  final String bodyEn;
  final String bodyUr;
  final String deepLinkRoute;
  final bool isRead;
  final DateTime? readAt;
  final DateTime createdAt;

  String localizedTitle(String languageCode) =>
      languageCode == 'ur' && titleUr.isNotEmpty ? titleUr : titleEn;

  String localizedBody(String languageCode) =>
      languageCode == 'ur' && bodyUr.isNotEmpty ? bodyUr : bodyEn;

  AppNotification copyWith({
    bool? isRead,
    DateTime? readAt,
  }) {
    return AppNotification(
      id: id,
      userId: userId,
      targetRole: targetRole,
      orderId: orderId,
      titleEn: titleEn,
      titleUr: titleUr,
      bodyEn: bodyEn,
      bodyUr: bodyUr,
      deepLinkRoute: deepLinkRoute,
      isRead: isRead ?? this.isRead,
      readAt: readAt ?? this.readAt,
      createdAt: createdAt,
    );
  }

  factory AppNotification.fromJson(Map<String, dynamic> json) {
    return AppNotification(
      id: (json['id'] as String?) ?? '',
      userId: (json['user_id'] as String?) ?? '',
      targetRole: (json['target_role'] as String?) ?? 'customer',
      orderId: json['order_id'] as String?,
      titleEn: (json['title_en'] as String?) ?? '',
      titleUr: (json['title_ur'] as String?) ?? '',
      bodyEn: (json['body_en'] as String?) ?? '',
      bodyUr: (json['body_ur'] as String?) ?? '',
      deepLinkRoute: (json['deep_link_route'] as String?) ?? '',
      isRead: (json['is_read'] as bool?) ?? false,
      readAt: parseDateTimeOrNull(json['read_at']),
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class NotificationListPage {
  const NotificationListPage({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
    required this.hasMore,
    required this.unreadCount,
  });

  final List<AppNotification> items;
  final int total;
  final int limit;
  final int offset;
  final bool hasMore;
  final int unreadCount;

  factory NotificationListPage.fromJson(Map<String, dynamic> json) {
    final rawItems = (json['items'] as List<dynamic>?) ?? const [];
    return NotificationListPage(
      items: rawItems
          .whereType<Map<String, dynamic>>()
          .map(AppNotification.fromJson)
          .toList(),
      total: parseIntSafe(json['total']),
      limit: parseIntSafe(json['limit'], 30),
      offset: parseIntSafe(json['offset']),
      hasMore: (json['has_more'] as bool?) ?? false,
      unreadCount: parseIntSafe(json['unread_count']),
    );
  }
}

class NotificationReadResult {
  const NotificationReadResult({
    required this.id,
    required this.isRead,
    required this.readAt,
  });

  final String id;
  final bool isRead;
  final DateTime readAt;

  factory NotificationReadResult.fromJson(Map<String, dynamic> json) {
    return NotificationReadResult(
      id: (json['id'] as String?) ?? '',
      isRead: (json['is_read'] as bool?) ?? true,
      readAt: parseDateTime(json['read_at']),
    );
  }
}

class NotificationReadAllResult {
  const NotificationReadAllResult({
    required this.markedCount,
    this.targetRole,
    required this.readAt,
  });

  final int markedCount;
  final String? targetRole;
  final DateTime readAt;

  factory NotificationReadAllResult.fromJson(Map<String, dynamic> json) {
    return NotificationReadAllResult(
      markedCount: parseIntSafe(json['marked_count']),
      targetRole: json['target_role'] as String?,
      readAt: parseDateTime(json['read_at']),
    );
  }
}

class DeviceToken {
  const DeviceToken({
    required this.id,
    required this.userId,
    required this.fcmToken,
    required this.platform,
    required this.isActive,
    required this.lastSeenAt,
    required this.createdAt,
  });

  final String id;
  final String userId;
  final String fcmToken;
  final String platform;
  final bool isActive;
  final DateTime lastSeenAt;
  final DateTime createdAt;

  factory DeviceToken.fromJson(Map<String, dynamic> json) {
    return DeviceToken(
      id: (json['id'] as String?) ?? '',
      userId: (json['user_id'] as String?) ?? '',
      fcmToken: (json['fcm_token'] as String?) ?? '',
      platform: (json['platform'] as String?) ?? 'android',
      isActive: (json['is_active'] as bool?) ?? true,
      lastSeenAt: parseDateTime(json['last_seen_at']),
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class DeviceTokenDeleteResult {
  const DeviceTokenDeleteResult({
    required this.id,
    required this.isActive,
  });

  final String id;
  final bool isActive;

  factory DeviceTokenDeleteResult.fromJson(Map<String, dynamic> json) {
    return DeviceTokenDeleteResult(
      id: (json['id'] as String?) ?? '',
      isActive: (json['is_active'] as bool?) ?? false,
    );
  }
}
