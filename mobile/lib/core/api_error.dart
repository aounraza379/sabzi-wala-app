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

  /// Parses FastAPI/Pydantic validation `details['errors']` into clean,
  /// user-readable field messages instead of generic `"Request validation failed."`.
  String get friendlyMessage {
    final rawErrors = details['errors'];
    if (rawErrors is List && rawErrors.isNotEmpty) {
      final parts = <String>[];
      for (final item in rawErrors) {
        if (item is Map) {
          final rawMsg = (item['msg'] ?? item['message'])?.toString().trim() ?? '';
          if (rawMsg.isEmpty) continue;
          final cleanedMsg = rawMsg.startsWith('Value error, ')
              ? rawMsg.substring('Value error, '.length).trim()
              : rawMsg;

          final rawLoc = item['loc'];
          String fieldLabel = '';
          if (rawLoc is List) {
            final segments = rawLoc
                .map((e) => e.toString())
                .where((s) =>
                    s != 'body' && s != 'query' && s != 'path' && s.isNotEmpty)
                .toList();
            if (segments.isNotEmpty) {
              fieldLabel = _formatFieldName(segments.last);
            }
          }

          parts.add(fieldLabel.isNotEmpty ? '$fieldLabel: $cleanedMsg' : cleanedMsg);
        } else if (item != null) {
          final text = item.toString().trim();
          if (text.isNotEmpty) parts.add(text);
        }
      }
      if (parts.isNotEmpty) {
        return parts.join('\n');
      }
    }
    return message;
  }

  static String _formatFieldName(String raw) {
    final words = raw
        .split('_')
        .where((w) => w.isNotEmpty)
        .map((w) => '${w[0].toUpperCase()}${w.substring(1)}')
        .toList();
    return words.join(' ');
  }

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
