import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:transit_api/transit_api.dart';

void main() {
  test(
    'public tracking opens the trip socket and closes on cancellation',
    () async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      final api = TransitApi(base: 'http://127.0.0.1:${server.port}/api/v1');
      final closed = Completer<void>();
      server.listen((request) async {
        expect(request.uri.path, '/ws/public/trips/demo');
        final ws = await WebSocketTransformer.upgrade(request);
        ws.listen((_) {}, onDone: closed.complete);
        ws.add('{"position":{"latitude":10.0,"longitude":76.0}}');
      });
      try {
        final data = await api
            .publicTrip('demo')
            .first
            .timeout(const Duration(seconds: 5));
        expect(data['position']['longitude'], 76.0);
        await closed.future.timeout(const Duration(seconds: 5));
      } finally {
        api.close();
        await server.close(force: true);
      }
    },
  );
}
