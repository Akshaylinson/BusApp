import 'dart:async';

import 'package:flutter/material.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

class TripMap extends StatefulWidget {
  final List<dynamic> route;
  final LatLng position;
  const TripMap({super.key, required this.route, required this.position});
  @override
  State<TripMap> createState() => _TripMapState();
}

class _TripMapState extends State<TripMap> {
  MapLibreMapController? controller;
  bool ready = false;
  Map<String, dynamic> get point => {
    'type': 'Point',
    'coordinates': [widget.position.longitude, widget.position.latitude],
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
    if (ready && old.position != widget.position) {
      unawaited(controller!.setGeoJsonSource('bus', point));
    }
  }

  @override
  Widget build(BuildContext context) => MapLibreMap(
    styleString: const String.fromEnvironment('MAP_STYLE_URL'),
    initialCameraPosition: CameraPosition(target: widget.position, zoom: 14),
    onMapCreated: (c) => controller = c,
    onStyleLoadedCallback: draw,
  );
}
