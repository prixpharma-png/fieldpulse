import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

class ApiException implements Exception {
  ApiException(this.status, this.message);
  final int? status; // null = no network
  final String message;

  /// 4xx (except 401/408/429) will never succeed by retrying.
  bool get permanent => status != null && status! >= 400 && status! < 500 && ![401, 408, 429].contains(status);
  bool get offline => status == null;
  @override
  String toString() => status == null ? 'No connection: $message' : 'Error $status: $message';
}

/// Talks to the FieldPulse backend (never to ERPNext directly).
class Api {
  Api({required this.baseUrl, http.Client? client, this.onTokens}) : _http = client ?? http.Client();

  String baseUrl;
  final http.Client _http;
  String? accessToken;
  String? refreshToken;
  void Function(String access, String refresh)? onTokens;
  static const timeout = Duration(seconds: 30);

  Uri _u(String path, [Map<String, String>? q]) =>
      Uri.parse('${baseUrl.replaceAll(RegExp(r'/+$'), '')}$path').replace(queryParameters: q);

  Future<Map<String, dynamic>> login(String username, String password, String deviceId) async {
    final r = await _send(() => _http.post(_u('/auth/login'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'username': username, 'password': password, 'device_id': deviceId})));
    _setTokens(r);
    return r['user'] as Map<String, dynamic>;
  }

  void _setTokens(Map<String, dynamic> r) {
    accessToken = r['access_token'] as String;
    refreshToken = r['refresh_token'] as String;
    onTokens?.call(accessToken!, refreshToken!);
  }

  Future<dynamic> get(String path, [Map<String, String>? q]) => _authed((h) => _http.get(_u(path, q), headers: h));

  Future<dynamic> post(String path, Map<String, dynamic> body) =>
      _authed((h) => _http.post(_u(path), headers: {...h, 'Content-Type': 'application/json'}, body: jsonEncode(body)));

  Future<dynamic> _authed(Future<http.Response> Function(Map<String, String>) call) async {
    try {
      return await _send(() => call({'Authorization': 'Bearer $accessToken'}));
    } on ApiException catch (e) {
      if (e.status != 401 || refreshToken == null) rethrow;
      // access token expired: refresh once and retry
      final r = await _send(() => _http.post(_u('/auth/refresh'),
          headers: {'Content-Type': 'application/json'}, body: jsonEncode({'refresh_token': refreshToken})));
      _setTokens(r);
      return _send(() => call({'Authorization': 'Bearer $accessToken'}));
    }
  }

  Future<dynamic> _send(Future<http.Response> Function() call) async {
    final http.Response r;
    try {
      r = await call().timeout(timeout);
    } on SocketException catch (e) {
      throw ApiException(null, e.message);
    } on TimeoutException {
      throw ApiException(null, 'timeout');
    } on http.ClientException catch (e) {
      throw ApiException(null, e.message);
    }
    final body = r.body.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    if (r.statusCode >= 400) {
      final detail = body is Map ? body['detail'] : null;
      throw ApiException(r.statusCode, detail is String ? detail : (detail ?? r.reasonPhrase).toString());
    }
    return body;
  }
}
