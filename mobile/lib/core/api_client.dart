import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/auth_me.dart';
import 'api_error.dart';

typedef TokenProvider = Future<String?> Function();

/// Typed HTTP client for Sabzi Wala FastAPI endpoints.
class ApiClient {
  ApiClient({
    required String baseUrl,
    required this._tokenProvider,
    http.Client? httpClient,
  })  : _baseUrl = baseUrl.endsWith('/')
            ? baseUrl.substring(0, baseUrl.length - 1)
            : baseUrl,
        _httpClient = httpClient ?? http.Client();

  final String _baseUrl;
  final TokenProvider _tokenProvider;
  final http.Client _httpClient;

  Future<Map<String, String>> _buildHeaders({bool hasBody = false}) async {
    final headers = <String, String>{
      'Accept': 'application/json',
    };
    if (hasBody) {
      headers['Content-Type'] = 'application/json';
    }
    final token = await _tokenProvider();
    if (token != null && token.isNotEmpty) {
      headers['Authorization'] = 'Bearer $token';
    }
    return headers;
  }

  Uri _uri(String path, [Map<String, String>? queryParameters]) {
    final parsed = Uri.parse('$_baseUrl$path');
    if (queryParameters == null || queryParameters.isEmpty) {
      return parsed;
    }
    return parsed.replace(queryParameters: queryParameters);
  }

  Map<String, dynamic> _decodeJsonObject(http.Response response) {
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiError.fromResponse(response.statusCode, response.body);
    }
    if (response.body.trim().isEmpty) {
      return const <String, dynamic>{};
    }
    final decoded = jsonDecode(response.body);
    if (decoded is Map<String, dynamic>) {
      return decoded;
    }
    return const <String, dynamic>{};
  }

  /// `GET /api/v1/auth/me?session_login=true|false`
  Future<AuthMe> getAuthMe({bool sessionLogin = false}) async {
    final headers = await _buildHeaders();
    final uri = _uri('/api/v1/auth/me', {
      'session_login': sessionLogin ? 'true' : 'false',
    });
    final response = await _httpClient.get(uri, headers: headers);
    final json = _decodeJsonObject(response);
    return AuthMe.fromJson(json);
  }

  /// `PATCH /api/v1/account/profile`
  Future<Map<String, dynamic>> updateProfile({
    String? fullName,
    String? contactPhone,
    String? preferredLanguage,
  }) async {
    final payload = <String, dynamic>{};
    if (fullName != null) {
      payload['full_name'] = fullName;
    }
    if (contactPhone != null) {
      payload['contact_phone'] = contactPhone;
    }
    if (preferredLanguage != null) {
      payload['preferred_language'] = preferredLanguage;
    }

    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.patch(
      _uri('/api/v1/account/profile'),
      headers: headers,
      body: jsonEncode(payload),
    );
    return _decodeJsonObject(response);
  }

  /// `POST /api/v1/account/security-events/password-changed`
  Future<void> recordPasswordChanged() async {
    final headers = await _buildHeaders(hasBody: true);
    final response = await _httpClient.post(
      _uri('/api/v1/account/security-events/password-changed'),
      headers: headers,
      body: jsonEncode(const <String, dynamic>{}),
    );
    _decodeJsonObject(response);
  }
}
