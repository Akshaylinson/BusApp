import 'package:driver/tracker.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator/geolocator.dart';

void main() {
  test('compact fixes retain sub-metre precision', () {
    expect(compactCoordinate(76.212234567891), 76.212235);
    expect(compactCoordinate(-10.123456789), -10.123457);
  });
  test('stationary sampling keeps heartbeat and resumes promptly', () {
    expect(sampleDelay(30, 0), 30);
    expect(sampleDelay(30, 1), 5);
    expect(locationConfig(false, 30).accuracy, LocationAccuracy.medium);
    expect(
      locationConfig(false, 30, preciseOnly: true).accuracy,
      LocationAccuracy.high,
    );
    expect(
      (locationConfig(false, 5) as AndroidSettings).intervalDuration,
      const Duration(seconds: 5),
    );
    final ios = locationConfig(true, 10) as AppleSettings;
    expect(ios.allowBackgroundLocationUpdates, isTrue);
    expect(ios.activityType, ActivityType.automotiveNavigation);
  });
}
