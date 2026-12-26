/// Seller verification status values from PostgreSQL `seller_profiles`.
enum SellerStatus {
  none,
  pendingVerification,
  additionalVerificationRequired,
  onHold,
  rejected,
  suspended,
  verifiedActive;

  static SellerStatus fromApi(String? raw) {
    switch (raw) {
      case 'PENDING_VERIFICATION':
        return SellerStatus.pendingVerification;
      case 'ADDITIONAL_VERIFICATION_REQUIRED':
        return SellerStatus.additionalVerificationRequired;
      case 'ON_HOLD':
        return SellerStatus.onHold;
      case 'REJECTED':
        return SellerStatus.rejected;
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
      case SellerStatus.additionalVerificationRequired:
        return 'ADDITIONAL_VERIFICATION_REQUIRED';
      case SellerStatus.onHold:
        return 'ON_HOLD';
      case SellerStatus.rejected:
        return 'REJECTED';
      case SellerStatus.suspended:
        return 'SUSPENDED';
      case SellerStatus.verifiedActive:
        return 'VERIFIED_ACTIVE';
    }
  }
}

/// Smart COD trust summary returned by `GET /api/v1/auth/me` and seller order detail.
class CodTrustSummary {
  const CodTrustSummary({
    this.tier = 'NEW',
    this.completedOrders = 0,
    this.verifiedRefusals30d = 0,
    this.maxCodPkr = 2000.0,
  });

  final String tier;
  final int completedOrders;
  final int verifiedRefusals30d;
  final double maxCodPkr;

  factory CodTrustSummary.fromJson(Map<String, dynamic>? json) {
    if (json == null) return const CodTrustSummary();
    final rawMax = json['max_cod_pkr'];
    double parsedMax = 2000.0;
    if (rawMax is num) {
      parsedMax = rawMax.toDouble();
    } else if (rawMax is String) {
      parsedMax = double.tryParse(rawMax) ?? 2000.0;
    }
    return CodTrustSummary(
      tier: (json['tier'] as String?) ?? 'NEW',
      completedOrders: (json['completed_orders'] as num?)?.toInt() ?? 0,
      verifiedRefusals30d:
          (json['verified_refusals_30d'] as num?)?.toInt() ?? 0,
      maxCodPkr: parsedMax,
    );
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
    this.codTrust = const CodTrustSummary(),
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
  final CodTrustSummary codTrust;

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
      codTrust: CodTrustSummary.fromJson(
        json['cod_trust'] as Map<String, dynamic>?,
      ),
    );
  }
}
