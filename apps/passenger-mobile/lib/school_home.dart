import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:maplibre_gl/maplibre_gl.dart';
import 'package:transit_api/transit_api.dart';
import 'package:transit_ui/transit_ui.dart';

import 'live_map.dart';
import 'notifications.dart';

const schoolTenant = String.fromEnvironment('SCHOOL_TENANT_ID');
const schoolName = String.fromEnvironment(
  'SCHOOL_NAME',
  defaultValue: 'School transport',
);

class SchoolHome extends StatefulWidget {
  const SchoolHome({super.key});
  @override
  State<SchoolHome> createState() => _SchoolState();
}

class _SchoolState extends State<SchoolHome> with WidgetsBindingObserver {
  final api = TransitApi(),
      push = PassengerPush(),
      code = TextEditingController();
  final storage = const FlutterSecureStorage();
  final path = '/school/app/$schoolTenant';
  final storageKey = 'guardian-$schoolTenant';
  WebSocket? socket;
  Timer? retry;
  int generation = 0;
  bool foreground = true, busy = false, ml = false;
  List<Json> trips = [];
  Json? snapshot, selected;
  String error = '', warning = '';
  String t(String en, String other) => ml ? other : en;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      load(restore: true);
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    foreground = state == AppLifecycleState.resumed;
    if (!foreground) {
      disconnect();
    } else if (api.token != null) {
      load();
    }
  }

  Future<void> register(String? token) async {
    if (api.token != null) {
      await api.request('$path/device', method: 'PUT', body: {'token': token});
    }
  }

  String? preferredTrip, preferredStop;
  Future<void> load({bool restore = false, bool pair = false}) async {
    if (busy || !mounted) return;
    setState(() {
      busy = true;
      error = '';
    });
    disconnect();
    try {
      if (restore) api.token = await storage.read(key: storageKey);
      if (pair) {
        final reply = await api.request(
          '$path/pair',
          method: 'POST',
          body: {'code': code.text.trim()},
        );
        api.token = reply['session'];
        code.clear();
        await storage.write(key: storageKey, value: api.token);
      }
      if (api.token == null) return;
      trips = await api.list('$path/trips');
      try {
        await push.start((data) {
          preferredTrip = data['trip_id'];
          preferredStop = data['route_stop_id'];
          if (foreground && !busy) load();
        }, register);
        if (livePush) {
          final token = await push.token();
          await register(token);
          warning = token == null
              ? t('Notifications disabled', 'അറിയിപ്പുകൾ ഓഫാണ്')
              : '';
        } else {
          warning = t(
            'Demo · Push delivery disabled',
            'ഡെമോ · അറിയിപ്പുകൾ ഓഫാണ്',
          );
        }
      } catch (_) {
        warning = t(
          'Push unavailable. Refresh to retry.',
          'അറിയിപ്പുകൾ ലഭ്യമല്ല. വീണ്ടും ശ്രമിക്കുക.',
        );
      }
      if (!mounted) return;
      final assignment = preferredTrip == null
          ? (selected?['assignment_id'])
          : null;
      final id = preferredTrip ?? selected?['trip_id'],
          stop = preferredStop ?? selected?['occurrence_id'];
      preferredTrip = null;
      preferredStop = null;
      selected =
          trips
              .where(
                (r) => assignment != null
                    ? r['assignment_id'] == assignment
                    : r['trip_id'] == id && r['occurrence_id'] == stop,
              )
              .firstOrNull ??
          trips.firstOrNull;
      if (selected != null && foreground) connect(selected!);
    } catch (e) {
      trips = [];
      selected = null;
      if (e is TransitException && e.status == 403) {
        api.token = null;
        await storage.delete(key: storageKey);
      }
      error = e.toString();
    } finally {
      if (mounted) {
        setState(() {
          busy = false;
        });
      }
    }
  }

  void disconnect() {
    generation++;
    retry?.cancel();
    socket?.close();
    socket = null;
    snapshot = null;
  }

  Future<void> connect(Json trip) async {
    disconnect();
    final current = generation;
    final base = Uri.parse(api.base);
    final uri = base.replace(
      scheme: base.scheme == 'https' ? 'wss' : 'ws',
      path: '/ws/school/trips/${trip["trip_id"]}',
      queryParameters: {
        'tenant': schoolTenant,
        'occurrence': trip['occurrence_id'],
      },
    );
    try {
      final ws = await WebSocket.connect(
        uri.toString(),
        headers: {'Authorization': 'Bearer ${api.token}'},
      ).timeout(const Duration(seconds: 10));
      if (!mounted || current != generation) {
        await ws.close();
        return;
      }
      socket = ws;
      await for (final event in ws) {
        if (!mounted || current != generation) return;
        setState(() {
          snapshot = jsonDecode(event);
          error = '';
        });
      }
    } catch (_) {
      // Recheck the assignment before attempting another connection.
    }
    if (mounted && current == generation && foreground) {
      setState(() {
        snapshot = null;
        error = t('Checking trip access…', 'യാത്ര പരിശോധിക്കുന്നു…');
      });
      retry = Timer(const Duration(seconds: 5), () => load());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    disconnect();
    code.dispose();
    push.dispose();
    api.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final point = snapshot;
    final eta = point?['eta_seconds'];
    return Scaffold(
      appBar: AppBar(
        title: const Text(schoolName),
        actions: [
          LanguageButton(ml, () => setState(() => ml = !ml)),
          IconButton(
            onPressed: busy ? null : () => load(),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Text(
              t('School bus tracking', 'സ്കൂൾ ബസ് ട്രാക്കിംഗ്'),
              style: Theme.of(context).textTheme.headlineMedium,
            ),
            const SizedBox(height: 20),
            if (busy) const LinearProgressIndicator(),
            if (error.isNotEmpty) Text(error),
            if (api.token == null) ...[
              TextField(
                controller: code,
                autocorrect: false,
                enableSuggestions: false,
                decoration: InputDecoration(
                  labelText: t(
                    'Pairing code from your school',
                    'സ്കൂൾ നൽകിയ കോഡ്',
                  ),
                ),
              ),
              FilledButton(
                onPressed: busy ? null : () => load(pair: true),
                child: Text(t('Pair device', 'ബന്ധിപ്പിക്കുക')),
              ),
            ] else ...[
              if (warning.isNotEmpty) Text(warning),
              if (!busy && trips.isEmpty && error.isEmpty)
                Text(
                  t(
                    'No active trips. Refresh when the bus starts.',
                    'യാത്രകൾ സജീവമല്ല. ബസ് പുറപ്പെടുമ്പോൾ വീണ്ടും ശ്രമിക്കുക.',
                  ),
                ),
              for (final trip in trips)
                GuardianTripTile(
                  trip: trip,
                  selected: selected == trip,
                  onTap: busy
                      ? null
                      : () {
                          setState(() {
                            selected = trip;
                          });
                          connect(trip);
                        },
                ),
              if (point != null) ...[
                Text(
                  point['status'],
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                if (point['stale'] == true)
                  Text(
                    t(
                      'Delayed GPS · Last reported position',
                      'GPS വൈകുന്നു · അവസാനം ലഭിച്ച സ്ഥാനം',
                    ),
                  ),
                if (eta != null)
                  Text('~${(eta / 60).ceil()} ${t("min", "മിനിറ്റ്")}'),
                if (point['latitude'] != null &&
                    const String.fromEnvironment('MAP_STYLE_URL').isNotEmpty)
                  SizedBox(
                    height: 300,
                    child: TripMap(
                      key: ValueKey(point['trip_id']),
                      route: point['coordinates'] ?? const [],
                      position: LatLng(point['latitude'], point['longitude']),
                    ),
                  ),
                if (point['last_updated_at'] != null)
                  Text(
                    DateTime.parse(point['last_updated_at'])
                        .toLocal()
                        .toString(),
                  ),
              ],
            ],
          ],
        ),
      ),
    );
  }
}

class GuardianTripTile extends StatelessWidget {
  const GuardianTripTile({
    super.key,
    required this.trip,
    required this.selected,
    required this.onTap,
  });

  final Json trip;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => ListTile(
    selected: selected,
    leading: const Icon(Icons.directions_bus),
    title: Text(trip['student_name'] ?? trip['label']),
    subtitle: Text(
      trip['student_name'] == null
          ? trip['stop']
          : "${trip['label']} · ${trip['stop']}",
    ),
    onTap: onTap,
  );
}
