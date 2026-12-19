import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter/widgets.dart';

import 'package:geolocator/geolocator.dart';
import 'package:sqflite/sqflite.dart';
import 'package:transit_api/transit_api.dart';

class Tracker {
  final TransitApi api;
  final void Function(String) report;
  Database? _db;
  StreamSubscription<Position>? _stream;
  Future<void> _pending = Future.value();
  String? _trip;
  int interval = 10;
  DateTime? lastSample;
  final Future<void> Function(String) closed;
  Tracker(this.api, this.report, this.closed);

  Future<void> ready() async {
    if (!await Geolocator.isLocationServiceEnabled()) {
      throw StateError('Turn on device location.');
    }
    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied ||
        permission == LocationPermission.deniedForever) {
      throw StateError('Location permission is required to start tracking.');
    }
    _db ??= await openDatabase(
      'transit_driver.db',
      version: 1,
      onCreate: (db, _) async {
        await db.execute(
          'CREATE TABLE buffer(seq INTEGER PRIMARY KEY,trip TEXT NOT NULL,payload TEXT NOT NULL)',
        );
      },
    );
  }

  Future<void> start(String trip) async {
    await stop();
    _trip = trip;
    _preciseOnly = false;
    interval = 10;
    lastSample = null;
    await _db!.delete('buffer', where: 'trip <> ?', whereArgs: [trip]);
    _listen(trip);
    unawaited(_upload(trip));
  }

  bool _preciseOnly = false;
  int _nativeInterval = 10;
  Future<void> _adapt(String trip, int seconds) async {
    if (_trip != trip) return;
    interval = seconds;
    if (seconds == _nativeInterval) return;
    // Keep the running Android foreground service alive while locked.
    // Apply native changes on the next foreground acknowledgement.
    if (Platform.isAndroid &&
        WidgetsBinding.instance.lifecycleState != AppLifecycleState.resumed) {
      return;
    }
    await _stream?.cancel();
    if (_trip == trip) _listen(trip);
  }

  void _listen(String trip) {
    _nativeInterval = interval;
    final config = locationConfig(
      Platform.isIOS,
      interval,
      // An Android service may have to retain its fix quality until resume.
      preciseOnly: Platform.isAndroid || _preciseOnly,
    );
    _stream = Geolocator.getPositionStream(locationSettings: config).listen((
      point,
    ) {
      if (_trip == trip &&
          Platform.isIOS &&
          interval == 30 &&
          !_preciseOnly &&
          point.accuracy > 70) {
        _preciseOnly = true;
        unawaited(_adapt(trip, 10));
        return;
      }
      if (_trip != trip ||
          point.isMocked ||
          point.accuracy <= 0 ||
          point.accuracy > 70) {
        return;
      }
      if (lastSample != null &&
          point.timestamp.difference(lastSample!).inSeconds <
              sampleDelay(interval, point.speed) - 1) {
        return;
      }
      lastSample = point.timestamp;
      final packet = <String, dynamic>{
        'latitude': compactCoordinate(point.latitude),
        'longitude': compactCoordinate(point.longitude),
        'accuracy_m': (point.accuracy * 10).ceil() / 10,
        'speed_mps': (max(0, point.speed) * 100).round() / 100,
        if (point.heading >= 0 && point.heading <= 360 && point.speed >= 0.8)
          'heading_deg': point.heading.round(),
        'sequence': point.timestamp.microsecondsSinceEpoch,
        'recorded_at': point.timestamp.toUtc().toIso8601String(),
      };
      // Serialize small durable writes. A single uploader drains while GPS keeps recording.
      _pending = _pending
          .then((_) async {
            if (_trip != trip) return;
            await _db!.insert('buffer', {
              'seq': packet['sequence'],
              'trip': trip,
              'payload': jsonEncode(packet),
            }, conflictAlgorithm: ConflictAlgorithm.ignore);
            await _db!.rawDelete(
              'DELETE FROM buffer WHERE seq < ? OR seq NOT IN (SELECT seq FROM buffer ORDER BY seq DESC LIMIT 360)',
              [
                DateTime.now()
                    .subtract(const Duration(hours: 1))
                    .microsecondsSinceEpoch,
              ],
            );
            unawaited(_upload(trip));
          })
          .catchError((Object e) {
            report(e.toString());
          });
    }, onError: (Object e) => report(e.toString()));
  }

  Future<void>? _uploading;
  Future<void> _upload(String trip) {
    return _uploading ??= _drain(trip).whenComplete(() => _uploading = null);
  }

  Future<void> _drain(String trip) async {
    try {
      while (_trip == trip) {
        final batch = await _db!.query(
          'buffer',
          where: 'trip=?',
          whereArgs: [trip],
          orderBy: 'seq',
          limit: 100,
        );
        if (batch.isEmpty) return;
        final freshAfter = DateTime.now()
            .subtract(const Duration(seconds: 25))
            .microsecondsSinceEpoch;
        final stale = batch
            .takeWhile((r) => (r['seq'] as int) < freshAfter)
            .toList();
        final used = stale.isEmpty ? [batch.first] : stale;
        var feedback = stale.isEmpty
            ? 'GPS connected'
            : 'Buffered locations uploaded';
        try {
          if (stale.isEmpty) {
            final accepted = await api.request(
              '/driver/trips/$trip/location',
              method: 'POST',
              body: jsonDecode(used.first['payload'] as String),
            );
            await _adapt(trip, accepted['interval_seconds'] ?? 10);
          } else {
            await api.request(
              '/driver/trips/$trip/locations/batch',
              method: 'POST',
              body: {
                'locations': [
                  for (final r in used) jsonDecode(r['payload'] as String),
                ],
              },
            );
          }
        } on TransitException catch (e) {
          if ([401, 403, 404].contains(e.status) ||
              e.message == 'Trip has ended') {
            _trip = null;
            await _stream?.cancel();
            _stream = null;
            await clear(trip);
            await closed(trip);
            rethrow;
          }
          if (e.status != 422 &&
              !(e.status == 409 && e.message.contains('out of order'))) {
            rethrow;
          }
          feedback = e.message;
        }
        await _db!.delete(
          'buffer',
          where: 'trip=? AND seq<=?',
          whereArgs: [trip, used.last['seq']],
        );
        report(feedback);
      }
    } catch (e) {
      report('GPS upload paused · $e');
    }
  }

  Future<void> stop() async {
    _trip = null;
    await _stream?.cancel();
    _stream = null;
    await _pending;
    await _uploading;
  }

  Future<void> clear(String trip) async {
    await _db?.delete('buffer', where: 'trip=?', whereArgs: [trip]);
  }
}

// Bound JSON size for both live and replay packets without rounding
// sequence numbers or acquisition timestamps.
double compactCoordinate(double degrees) => (degrees * 1e6).round() / 1e6;

// Preserve a stationary heartbeat. A movement-only filter can make an
// active, parked vehicle indistinguishable from an offline phone.
int sampleDelay(int interval, double speed) =>
    interval == 30 && speed >= 0.8 ? 5 : interval;

LocationSettings locationConfig(
  bool ios,
  int seconds, {
  bool preciseOnly = false,
}) {
  final idle = seconds == 30;
  final accuracy = idle && !preciseOnly
      ? LocationAccuracy.medium
      : LocationAccuracy.high;
  if (ios) {
    return AppleSettings(
      accuracy: accuracy,
      activityType: ActivityType.automotiveNavigation,
      pauseLocationUpdatesAutomatically: false,
      allowBackgroundLocationUpdates: true,
      showBackgroundLocationIndicator: true,
    );
  }
  return AndroidSettings(
    accuracy: accuracy,
    intervalDuration: Duration(seconds: idle ? 15 : seconds),
    foregroundNotificationConfig: const ForegroundNotificationConfig(
      notificationTitle: 'Transit Driver',
      notificationText: 'Sharing bus location during your active trip',
      enableWakeLock: false,
    ),
  );
}
