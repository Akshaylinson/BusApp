import 'dart:async';

import 'package:battery_plus/battery_plus.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:transit_api/transit_api.dart';
import 'package:transit_ui/transit_ui.dart';

import 'tracker.dart';

void main() =>
    runApp(MaterialApp(theme: transitTheme(), home: const DriverHome()));

class DriverHome extends StatefulWidget {
  const DriverHome({super.key});
  @override
  State<DriverHome> createState() => _DriverState();
}

class _DriverState extends State<DriverHome> {
  final api = TransitApi(), store = const FlutterSecureStorage();
  final login = TextEditingController(), password = TextEditingController();
  late final tracker = Tracker(
    api,
    (message) {
      if (mounted) setState(() => status = message);
    },
    (id) async {
      if (trip == id) {
        trip = null;
        await store.delete(key: 'trip');
        if (mounted) setState(() {});
      }
    },
  );
  List<Json> services = [];
  String? trip;
  Timer? batteryTimer;
  int? level;

  Future<void> checkBattery() async {
    if (trip == null) return;
    try {
      final reading = await Battery().batteryLevel;
      if (mounted) setState(() => level = reading);
    } catch (_) {
      // Battery telemetry must never prevent location reporting.
    }
  }

  String status = '';
  bool busy = false, ml = false;
  String t(String en, String other) => ml ? other : en;
  @override
  void initState() {
    super.initState();
    batteryTimer = Timer.periodic(
      const Duration(minutes: 2),
      (_) => checkBattery(),
    );
    api.refresh = () async {
      final refresh = await store.read(key: 'refresh');
      if (refresh == null) throw TransitException(401, 'Sign in again');
      final r = await api.request(
        '/auth/refresh',
        method: 'POST',
        body: {'refresh_token': refresh},
      );
      api.token = r['access_token'];
      await store.write(key: 'refresh', value: r['refresh_token']);
      await store.write(key: 'session', value: api.token);
    };
    WidgetsBinding.instance.addPostFrameCallback((_) {
      run(() async {
        api.token = await store.read(key: 'session');
        trip = await store.read(key: 'trip');
        unawaited(checkBattery());
        if (api.token != null) {
          if (trip != null) await verifyTrip();
          await fetch();
        }
      });
    });
  }

  Future<void> run(Future<void> Function() work) async {
    if (busy) return;
    setState(() {
      busy = true;
      status = '';
    });
    try {
      await work();
    } on TransitException catch (e) {
      if (e.status == 401 && api.token != null) {
        await tracker.stop();
        if (trip != null) await tracker.clear(trip!);
        trip = null;
        api.token = null;
        await store.deleteAll();
      }
      status = e.toString();
    } catch (e) {
      status = e.toString();
    }
    if (mounted) setState(() => busy = false);
  }

  Future<void> fetch() async {
    services = await api.list('/driver/services/today');
  }

  Future<bool> verifyTrip() async {
    final id = trip;
    if (id == null) return false;
    try {
      final session = await api.request('/driver/trips/$id/session');
      if (session['active'] == true) return true;
    } on TransitException catch (e) {
      if (e.status != 404) rethrow;
    }
    await tracker.stop();
    await tracker.clear(id);
    await store.delete(key: 'trip');
    trip = null;
    status = t('This trip has closed.', 'യാത്ര അവസാനിച്ചു.');
    return false;
  }

  Future<void> signIn() async {
    final r = await api.request(
      '/auth/login',
      method: 'POST',
      body: {'login': login.text, 'password': password.text},
    );
    if (r['role'] != 'driver') throw StateError('Driver account required');
    api.token = r['access_token'];
    await store.write(key: 'session', value: api.token);
    await store.write(key: 'refresh', value: r['refresh_token']);
    password.clear();
    await fetch();
  }

  Future<void> start(Json s) async {
    await tracker.ready();
    final r = await api.request(
      '/driver/trips/start',
      method: 'POST',
      body: {'service_id': s['service_id'], 'vehicle_id': s['vehicle_id']},
    );
    trip = r['trip_id'];
    unawaited(checkBattery());
    await store.write(key: 'trip', value: trip);
    await tracker.start(trip!);
  }

  Future<void> end() async {
    final id = trip!;
    await tracker.stop();
    await api.request('/driver/trips/$id/end', method: 'POST');
    await tracker.clear(id);
    trip = null;
    await store.delete(key: 'trip');
    await fetch();
  }

  @override
  void dispose() {
    batteryTimer?.cancel();
    tracker.stop();
    api.close();
    login.dispose();
    password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Transit Driver'),
      actions: [LanguageButton(ml, () => setState(() => ml = !ml))],
    ),
    body: SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(24),
        children: [
          Text(
            trip != null
                ? t('Trip active', 'യാത്ര സജീവമാണ്')
                : api.token == null
                ? t('Driver sign-in', 'ഡ്രൈവർ പ്രവേശനം')
                : t('Assigned departures', 'അനുവദിച്ച സർവീസുകൾ'),
            style: Theme.of(context).textTheme.headlineMedium,
          ),
          const SizedBox(height: 20),
          if (api.token == null) ...[
            TextField(
              controller: login,
              decoration: InputDecoration(labelText: t('Login', 'ലോഗിൻ')),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: password,
              obscureText: true,
              decoration: InputDecoration(
                labelText: t('Password', 'പാസ്‌വേഡ്'),
              ),
            ),
            const SizedBox(height: 18),
            FilledButton(
              onPressed: busy ? null : () => run(signIn),
              child: Text(t('Sign in', 'പ്രവേശിക്കുക')),
            ),
          ] else if (trip != null) ...[
            Text(
              t(
                'Keep the phone powered during the trip. End the trip after parking.',
                'യാത്രയിൽ ഫോൺ ചാർജ് ചെയ്യുക. പാർക്ക് ചെയ്ത ശേഷം യാത്ര അവസാനിപ്പിക്കുക.',
              ),
            ),
            FilledButton(
              onPressed: busy ? null : () => run(end),
              child: Text(t('End trip', 'യാത്ര അവസാനിപ്പിക്കുക')),
            ),
            OutlinedButton(
              onPressed: busy
                  ? null
                  : () => run(() async {
                      if (!await verifyTrip()) {
                        await fetch();
                        return;
                      }
                      await tracker.ready();
                      await tracker.start(trip!);
                    }),
              child: Text(t('Resume GPS', 'GPS പുനരാരംഭിക്കുക')),
            ),
          ] else ...[
            for (final s in services)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(s['name']),
                      Text("${s['label']} · ${s['departure']} IST"),
                      FilledButton(
                        onPressed: busy || s['ended_at'] != null
                            ? null
                            : () => run(() => start(s)),
                        child: Text(
                          s['ended_at'] != null
                              ? t('Completed', 'പൂർത്തിയായി')
                              : t(
                                  'Start while parked',
                                  'പാർക്ക് ചെയ്ത ശേഷം ആരംഭിക്കുക',
                                ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            if (services.isEmpty)
              Text(t('No assignments loaded.', 'സർവീസുകൾ ലഭ്യമല്ല.')),
            TextButton(
              onPressed: busy ? null : () => run(fetch),
              child: Text(t('Refresh', 'പുതുക്കുക')),
            ),
            TextButton(
              onPressed: busy
                  ? null
                  : () => run(() async {
                      try {
                        await api.request('/auth/logout', method: 'POST');
                      } on TransitException catch (e) {
                        if (e.status != 401) rethrow;
                      }
                      api.token = null;
                      await store.delete(key: 'session');
                      await store.delete(key: 'refresh');
                    }),
              child: Text(t('Sign out', 'പുറത്തുകടക്കുക')),
            ),
          ],
          if (busy) const LinearProgressIndicator(),
          if (trip != null && (level ?? 100) < 20)
            Text(
              t(
                'Battery low ($level%) · Connect charger',
                'ബാറ്ററി കുറവാണ് ($level%) · ചാർജർ ബന്ധിപ്പിക്കുക',
              ),
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          if (status.isNotEmpty) Text(status, semanticsLabel: status),
        ],
      ),
    ),
  );
}
