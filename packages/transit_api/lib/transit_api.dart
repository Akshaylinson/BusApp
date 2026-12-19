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

  /// Cancelling the subscription also closes a pending handshake on completion.
  Stream<Json> publicTrip(String id) {
    final origin = Uri.parse(base);
    final uri = origin.replace(
      scheme: origin.scheme == 'https' ? 'wss' : 'ws',
      path: '/ws/public/trips/$id',
      query: null,
    );
    WebSocket? socket;
    var cancelled = false;
    late final StreamController<Json> events;
    Future<void> open() async {
      try {
        final ws = await WebSocket.connect(uri.toString());
        socket = ws;
        if (cancelled) return;
        await for (final frame in ws) {
          if (cancelled) return;
          events.add(jsonDecode(frame as String) as Json);
        }
      } catch (e, stack) {
        if (!cancelled) events.addError(e, stack);
      } finally {
        unawaited(socket?.close());
        if (!cancelled) unawaited(events.close());
      }
    }

    events = StreamController<Json>(
      onListen: open,
      onCancel: () {
        cancelled = true;
        unawaited(socket?.close());
      },
    );
    return events.stream;
  }

  Future<List<Json>> list(String path) async =>
      List<Json>.from(await request(path));
  void close() => _client.close(force: true);
}
