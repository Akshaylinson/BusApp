import 'dart:async';
import 'dart:io';

import 'package:driver/tracker.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator/geolocator.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:transit_api/transit_api.dart';

class SimulatedLocation extends GeolocatorPlatform {
  final points = StreamController<Position>.broadcast();
  final intervals = <int>[];
  @override
  Future<bool> isLocationServiceEnabled() async => true;
  @override
  Future<LocationPermission> checkPermission() async =>
      LocationPermission.always;
  @override
  Stream<Position> getPositionStream({LocationSettings? locationSettings}) {
    intervals.add(
      (locationSettings as AndroidSettings).intervalDuration!.inSeconds,
    );
    return points.stream;
  }
}

class FeedbackApi extends TransitApi {
  final replies = [5, 10, 30];
  @override
  Future<dynamic> request(
    String path, {
    String method = 'GET',
    Json? body,
    bool retry = true,
  }) async {
    expect(path, '/driver/trips/demo/location');
    return {'interval_seconds': replies.removeAt(0)};
  }
}

void main() {
  test(
    'real buffer and uploader adapt to 5, 10 and 30 second feedback',
    () async {
      sqfliteFfiInit();
      final dir = await Directory.systemTemp.createTemp('gps-feedback');
      databaseFactory = databaseFactoryFfi;
      await databaseFactory.setDatabasesPath(dir.path);
      final old = GeolocatorPlatform.instance, gps = SimulatedLocation();
      GeolocatorPlatform.instance = gps;
      final api = FeedbackApi();
      final reports = StreamController<String>.broadcast();
      final tracker = Tracker(api, reports.add, (_) async {});
      try {
        await tracker.ready();
        await tracker.start('demo');
        final at = DateTime.now().toUtc();
        var delta = 0;
        for (final expected in [5, 10, 30]) {
          final feedback = reports.stream.first.timeout(
            const Duration(seconds: 5),
          );
          gps.points.add(
            Position(
              longitude: 76.2,
              latitude: 10.5,
              timestamp: at.add(Duration(seconds: delta)),
              accuracy: 7,
              altitude: 0,
              altitudeAccuracy: 0,
              heading: 90,
              headingAccuracy: 0,
              speed: 5,
              speedAccuracy: 0,
            ),
          );
          expect(await feedback, 'GPS connected');
          expect(tracker.interval, expected);
          delta += expected;
        }
        expect(gps.intervals, [10, 5, 10, 15]);
      } finally {
        await tracker.stop();
        GeolocatorPlatform.instance = old;
        await gps.points.close();
        await reports.close();
        await (await databaseFactory.openDatabase(
          '${dir.path}/transit_driver.db',
        )).close();
        await dir.delete(recursive: true);
        api.close();
      }
    },
  );
}
