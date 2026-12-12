import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:transit_models/transit_models.dart';
export 'package:transit_models/transit_models.dart';

class TransitApi {
  final String base;
  final HttpClient _client = HttpClient()
    ..connectionTimeout = const Duration(seconds: 6);
  String? token;
  Future<void> Function()? refresh;
  Future<void>? _refreshing;
  TransitApi({
    this.base = const String.fromEnvironment(
      'API_BASE_URL',
      defaultValue: 'http://10.0.2.2:8080/api/v1',
    ),
  });
  Future<dynamic> request(
    String path, {
    String method = 'GET',
    Json? body,
    bool retry = true,
  }) async {
    final usedToken = token;
    final request = await _client
        .openUrl(method, Uri.parse('$base$path'))
        .timeout(const Duration(seconds: 8));
    request.headers.contentType = ContentType.json;
    if (token != null)
      request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    if (body != null) request.write(jsonEncode(body));
    final response = await request.close().timeout(const Duration(seconds: 12));
    final raw = await response
        .transform(utf8.decoder)
        .join()
        .timeout(const Duration(seconds: 8));
    final data = jsonDecode(raw);
    if (response.statusCode == 401 &&
        retry &&
        refresh != null &&
        !path.startsWith('/auth/')) {
      if (token == usedToken) {
        await (_refreshing ??= refresh!().whenComplete(
          () => _refreshing = null,
        ));
      }
      return this.request(path, method: method, body: body, retry: false);
    }
    if (response.statusCode >= 400)
      throw TransitException(
        response.statusCode,
        data['message'] ?? 'Request failed',
      );
    return data;
  }

  Future<List<Json>> list(String path) async =>
      List<Json>.from(await request(path));
  void close() => _client.close(force: true);
}
