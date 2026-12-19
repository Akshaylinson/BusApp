import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:passenger/trip_feed.dart';
import 'package:transit_api/transit_api.dart';

class FeedApi extends TransitApi {
  final streams = <StreamController<Json>>[];
  final fallback = Completer<Json>();
  int reads = 0;
  @override
  Stream<Json> publicTrip(String id) {
    expectSync(id, 'trip');
    final stream = StreamController<Json>();
    streams.add(stream);
    return stream.stream;
  }

  @override
  Future<dynamic> request(
    String path, {
    String method = 'GET',
    Json? body,
    bool retry = true,
  }) {
    expectSync(path, '/public/trips/trip/status');
    reads++;
    return fallback.future;
  }
}

void main() {
  testWidgets('silent socket times out and disposed feed cannot retry', (
    tester,
  ) async {
    final api = FeedApi();
    final feed = TripFeed(api, 'trip', (_, _, _) {})..start();
    await tester.pump(const Duration(seconds: 24));
    expect(api.reads, 0);
    await tester.pump(const Duration(seconds: 1));
    expect(api.reads, 1);
    expect(api.streams.single.hasListener, isFalse);
    feed.dispose();
    api.fallback.complete({'version': 1});
    await tester.pump(const Duration(seconds: 60));
    expect(api.streams, hasLength(1));
    api.close();
  });

  testWidgets(
    'socket only, one fallback per outage and bounded exponential retry',
    (tester) async {
      final api = FeedApi();
      Json? latest;
      final feed = TripFeed(api, 'trip', (data, _, _) {
        latest = data;
      })..start();
      api.streams.single.add({'version': 1});
      await tester.idle();
      expect(latest?['version'], 1);
      expect(api.reads, 0);
      for (final seconds in [1, 2, 4, 8, 16, 30, 30]) {
        final count = api.streams.length;
        api.streams.last.addError(StateError('disconnected'));
        await tester.idle();
        if (count == 1) {
          expect(api.reads, 1);
          api.fallback.complete({'version': 2});
          await tester.idle();
          expect(latest?['version'], 2);
        }
        await tester.pump(Duration(milliseconds: seconds * 1000 - 1));
        expect(api.streams.length, count);
        await tester.pump(const Duration(milliseconds: 1));
        expect(api.streams.length, count + 1);
        expect(api.reads, 1);
      }
      api.streams.last.add({'version': 3});
      await tester.idle();
      expect(latest?['version'], 3);
      feed.dispose();
      await tester.idle();
      expect(api.streams.last.hasListener, isFalse);
      api.close();
    },
  );
  testWidgets('late fallback cannot replace a reconnected snapshot', (
    tester,
  ) async {
    final api = FeedApi();
    Json? latest;
    final feed = TripFeed(api, 'trip', (data, _, _) {
      latest = data;
    })..start();
    unawaited(api.streams.single.close());
    await tester.idle();
    await tester.pump(const Duration(seconds: 1));
    api.streams.last.add({'version': 5});
    await tester.idle();
    api.fallback.complete({'version': 1});
    await tester.idle();
    expect(latest?['version'], 5);
    feed.dispose();
    api.close();
  });
}
