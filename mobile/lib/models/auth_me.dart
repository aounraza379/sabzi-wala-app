/// Seller verification status values from PostgreSQL `seller_profiles`.
enum SellerStatus {
  none,
  pendingVerification,
  onHold,
  suspended,
  verifiedActive;

  static SellerStatus fromApi(String? raw) {
    switch (raw) {
      case 'PENDING_VERIFICATION':
        return SellerStatus.pendingVerification;
      case 'ON_HOLD':
        return SellerStatus.onHold;
      case 'SUSPENDED':
        return SellerStatus.suspended;
      case 'VERIFIED_ACTIVE':
        return SellerStatus.verifiedActive;
      case 'NONE':
      default:
        return SellerStatus.none;
    }
  }

  String get apiValue {
    switch (this) {
      case SellerStatus.none:
        return 'NONE';
      case SellerStatus.pendingVerification:
        return 'PENDING_VERIFICATION';
      case SellerStatus.onHold:
        return 'ON_HOLD';
      case SellerStatus.suspended:
        return 'SUSPENDED';
      case SellerStatus.verifiedActive:
        return 'VERIFIED_ACTIVE';
    }
  }
}

/// Response model for `GET /api/v1/auth/me` (`docs/06_API_SPECIFICATIONS.md` §3.1).
class AuthMe {
  const AuthMe({
    required this.userId,
    required this.fullName,
    required this.email,
    required this.contactPhone,
    required this.preferredLanguage,
    required this.roles,
    required this.sellerStatus,
    required this.sellerId,
    required this.isRestricted,
    required this.restrictionUntil,
    required this.isBanned,
  });

  final String userId;
  final String? fullName;
  final String? email;
  final String? contactPhone;
  final String preferredLanguage;
  final List<String> roles;
  final SellerStatus sellerStatus;
  final String? sellerId;
  final bool isRestricted;
  final DateTime? restrictionUntil;
  final bool isBanned;

  bool get hasCustomerOrSellerRole =>
      roles.contains('customer') || roles.contains('seller');

  bool get hasAdminRole =>
      roles.contains('operational_admin') || roles.contains('super_admin');

  /// Admin-only accounts are blocked from the mobile app (`docs/04` §4.2).
  bool get isAdminOnly => hasAdminRole && !hasCustomerOrSellerRole;

  factory AuthMe.fromJson(Map<String, dynamic> json) {
    final rawRoles = json['roles'];
    final roles = rawRoles is List
        ? rawRoles.whereType<String>().toList(growable: false)
        : const <String>[];

    final rawRestrictionUntil = json['restriction_until'];
    DateTime? parsedRestrictionUntil;
    if (rawRestrictionUntil is String && rawRestrictionUntil.isNotEmpty) {
      parsedRestrictionUntil = DateTime.tryParse(rawRestrictionUntil);
    }

    return AuthMe(
      userId: json['user_id'] as String,
      fullName: json['full_name'] as String?,
      email: json['email'] as String?,
      contactPhone: json['contact_phone'] as String?,
      preferredLanguage: (json['preferred_language'] as String?) ?? 'en',
      roles: roles,
      sellerStatus: SellerStatus.fromApi(json['seller_status'] as String?),
      sellerId: json['seller_id'] as String?,
      isRestricted: (json['is_restricted'] as bool?) ?? false,
      restrictionUntil: parsedRestrictionUntil,
      isBanned: (json['is_banned'] as bool?) ?? false,
    );
  }
}
