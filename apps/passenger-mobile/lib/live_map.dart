import 'dart:async';

import 'package:flutter/material.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

/// Animates only between received fixes, never past the last reported point.
class PositionInterpolator {
  final DateTime Function() now;
  final VoidCallback repaint;
  final Duration initialInterval;
  late DateTime _startTime;
  late Duration _pingInterval;
  late LatLng _from, _to;
  LatLng current;
  Timer? _timer;

  PositionInterpolator(
    this.current,
    this.repaint, {
    this.initialInterval = const Duration(seconds: 10),
    DateTime Function()? clock,
  }) : now = clock ?? DateTime.now {
    _startTime = now();
    _to = current;
    _pingInterval = initialInterval;
  }

  void move(LatLng destination) {
    // Heartbeats and ETA refinements may repeat the same GPS fix.
    if (_to == destination) return;
    final time = now();
    final elapsed = time.difference(_startTime);
    if (elapsed.inMilliseconds >= 500) {
      _pingInterval = Duration(
        milliseconds: elapsed.inMilliseconds.clamp(500, 30000),
      );
    }
    _startTime = time;
    _from = current;
    _to = destination;
    _timer?.cancel();
    _timer = Timer.periodic(const Duration(milliseconds: 100), (timer) {
      final fraction =
          (now().difference(_startTime).inMicroseconds /
                  _pingInterval.inMicroseconds)
              .clamp(0.0, 1.0);
      if (fraction >= 1) {
        current = _to;
        timer.cancel();
      } else {
        current = LatLng(
          _from.latitude + (_to.latitude - _from.latitude) * fraction,
          _from.longitude + (_to.longitude - _from.longitude) * fraction,
        );
      }
      repaint();
    });
  }

  void dispose() => _timer?.cancel();
}

class TripMap extends StatefulWidget {
  final List<dynamic> route;
  final LatLng position;
  final Duration pingInterval;
  const TripMap({
    super.key,
    required this.route,
    required this.position,
    this.pingInterval = const Duration(seconds: 10),
  });
  @override
  State<TripMap> createState() => _TripMapState();
}

class _TripMapState extends State<TripMap> {
  MapLibreMapController? controller;
  bool ready = false;
  late final PositionInterpolator marker;

  @override
  void initState() {
    super.initState();
    marker = PositionInterpolator(widget.position, () {
      if (ready && mounted) {
        unawaited(controller!.setGeoJsonSource('bus', point));
      }
    }, initialInterval: widget.pingInterval);
  }

  @override
  void dispose() {
    marker.dispose();
    super.dispose();
  }

  Map<String, dynamic> get point => {
    'type': 'Point',
    'coordinates': [marker.current.longitude, marker.current.latitude],
  };
  Future<void> draw() async {
    final c = controller;
    if (c == null) return;
    if (widget.route.isNotEmpty) {
      await c.addGeoJsonSource('route', {
        'type': 'LineString',
        'coordinates': widget.route,
      });
      if (!mounted) return;
      await c.addLineLayer(
        'route',
        'route-line',
        const LineLayerProperties(lineColor: '#25725a', lineWidth: 4),
      );
      if (!mounted) return;
    }
    await c.addGeoJsonSource('bus', point);
    if (!mounted) return;
    await c.addCircleLayer(
      'bus',
      'bus-marker',
      const CircleLayerProperties(
        circleColor: '#193d36',
        circleRadius: 7,
        circleStrokeColor: '#ffffff',
        circleStrokeWidth: 2,
      ),
    );
    if (!mounted) return;
    ready = true;
    await c.setGeoJsonSource('bus', point);
  }

  @override
  void didUpdateWidget(TripMap old) {
    super.didUpdateWidget(old);
    marker.move(widget.position);
  }

  @override
  Widget build(BuildContext context) => MapLibreMap(
    styleString: const String.fromEnvironment('MAP_STYLE_URL'),
    initialCameraPosition: CameraPosition(target: widget.position, zoom: 14),
    onMapCreated: (c) => controller = c,
    onStyleLoadedCallback: draw,
  );
}
