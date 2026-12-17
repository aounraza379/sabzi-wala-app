import 'dart:convert';

/// Canonical API error matching `docs/06_API_SPECIFICATIONS.md` §2.2.
class ApiError implements Exception {
  const ApiError({
    required this.statusCode,
    required this.code,
    required this.message,
    this.details = const <String, dynamic>{},
    this.requestId = '',
  });

  final int statusCode;
  final String code;
  final String message;
  final Map<String, dynamic> details;
  final String requestId;

  bool get isAnonymized => code == 'ACCOUNT_ANONYMIZED';
  bool get isBanned => code == 'ACCOUNT_BANNED';
  bool get isRestricted => code == 'ACCOUNT_RESTRICTED';
  bool get isUnauthenticated =>
      statusCode == 401 || code == 'UNAUTHENTICATED' || code == 'TOKEN_EXPIRED';

  factory ApiError.fromJson(int statusCode, Map<String, dynamic> json) {
    final errorNode = json['error'];
    if (errorNode is Map<String, dynamic>) {
      final rawDetails = errorNode['details'];
      return ApiError(
        statusCode: statusCode,
        code: (errorNode['code'] as String?) ?? 'UNKNOWN_ERROR',
        message: (errorNode['message'] as String?) ?? 'Unexpected error.',
        details: rawDetails is Map<String, dynamic>
            ? rawDetails
            : const <String, dynamic>{},
        requestId: (errorNode['request_id'] as String?) ?? '',
      );
    }

    return ApiError(
      statusCode: statusCode,
      code: (json['code'] as String?) ?? 'UNKNOWN_ERROR',
      message: (json['message'] as String?) ??
          (json['detail'] as String?) ??
          'Unexpected error.',
    );
  }

  factory ApiError.fromResponse(int statusCode, String body) {
    if (body.trim().isEmpty) {
      return ApiError(
        statusCode: statusCode,
        code: 'HTTP_$statusCode',
        message: 'Request failed with status $statusCode.',
      );
    }

    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) {
        return ApiError.fromJson(statusCode, decoded);
      }
    } catch (_) {
      // Fall back to plain-text error below.
    }

    return ApiError(
      statusCode: statusCode,
      code: 'HTTP_$statusCode',
      message: body,
    );
  }

  @override
  String toString() => 'ApiError($statusCode, $code): $message';
}
