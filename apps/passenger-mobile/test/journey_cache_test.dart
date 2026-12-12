import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:passenger/journey_cache.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:transit_api/transit_api.dart';

class TestApi extends TransitApi {
  Object? failure;
  @override
  Future<dynamic> request(
    String path, {
    String method = 'GET',
    Json? body,
    bool retry = true,
  }) async {
    if (failure != null) throw failure!;
    return [
      {'id': 'occurrence'},
    ];
  }
}

void main() {
  sqfliteFfiInit();
  test('cached reads and unsent edits survive restart; authorization errors stay visible', () async {
    final directory = await Directory.systemTemp.createTemp('journey-cache-');
    final path = '${directory.path}/test.db';
    final api = TestApi();
    var db = await databaseFactoryFfi.openDatabase(path);
    try {
      await JourneyCache.upgrade(db);
      var cache = JourneyCache(db);
      var offline = false;
      await cache.fetch('/itinerary', api, () => offline = true);
      expect(offline, isFalse);
      await cache.save('journey', '/regular/1', 'PATCH', {
        'version': 2,
      }, 'Service A');
      await cache.save('journey', '/regular/1', 'PATCH', {
        'version': 2,
        'paused': true,
      }, 'Service A');
      await db.close();
      db = await databaseFactoryFfi.openDatabase(path);
      cache = JourneyCache(db);
      api.failure = const SocketException('Offline');
      expect(
        (await cache.fetch(
          '/itinerary',
          api,
          () => offline = true,
        )).single['id'],
        'occurrence',
      );
      expect(offline, isTrue);
      expect((await cache.pending()).single['body'], contains('"paused":true'));
      api.failure = TransitException(403, 'Forbidden');
      await expectLater(
        cache.fetch('/itinerary', api, () {}),
        throwsA(isA<TransitException>()),
      );
      await cache.discard('journey');
      expect(await cache.pending(), isEmpty);
    } finally {
      await db.close();
      api.close();
      await directory.delete(recursive: true);
    }
  });
}
