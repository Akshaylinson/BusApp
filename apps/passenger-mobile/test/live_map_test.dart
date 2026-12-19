import 'package:flutter_test/flutter_test.dart';
import 'package:maplibre_gl/maplibre_gl.dart';
import 'package:passenger/live_map.dart';

void main() {
  testWidgets(
    'interpolates, retargets from the visible point, stops at destination and disposes',
    (tester) async {
      var frames = 0;
      final marker = PositionInterpolator(const LatLng(10, 70), () {
        frames++;
      }, clock: tester.binding.clock.now);
      marker.move(const LatLng(12, 74));
      await tester.pump(const Duration(seconds: 5));
      expect(frames, 50);
      expect(marker.current, const LatLng(11, 72));
      marker.move(const LatLng(13, 76));
      await tester.pump(const Duration(milliseconds: 2500));
      expect(marker.current, const LatLng(12, 74));
      marker.move(const LatLng(13, 76));
      await tester.pump(const Duration(seconds: 4));
      expect(marker.current, const LatLng(13, 76));
      expect(frames, 100);
      marker.move(const LatLng(14, 77));
      marker.dispose();
      await tester.pump(const Duration(seconds: 10));
      expect(frames, 100);
    },
  );
}
