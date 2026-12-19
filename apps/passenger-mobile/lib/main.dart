import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:app_links/app_links.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

import 'notifications.dart';
import 'school_home.dart';
import 'regular_editor.dart';
import 'journey_cache.dart';
import 'live_map.dart';
import 'scan.dart';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:sqflite/sqflite.dart';
import 'package:transit_api/transit_api.dart';
import 'package:transit_ui/transit_ui.dart';

void main() => runApp(
  MaterialApp(
    theme: transitTheme(),
    home: schoolTenant.isEmpty ? const PassengerHome() : const SchoolHome(),
  ),
);

class PassengerHome extends StatefulWidget {
  const PassengerHome({super.key});
  @override
  State<PassengerHome> createState() => _PassengerState();
}

class _PassengerState extends State<PassengerHome> with WidgetsBindingObserver {
  final api = TransitApi(), storage = const FlutterSecureStorage();
  final push = PassengerPush();
  StreamSubscription<Uri>? links;
  List<Json> regular = [];
  late JourneyCache cache;
  List<Map<String, Object?>> pending = [];
  Database? db;
  WebSocket? socket;
  Timer? reconnect;
  int generation = 0;
  List<Json> stops = [], services = [], journeys = [];
  String? pickup, dest, tripId, occ;
  Json? selected, snapshot;
  int tab = 0;
  bool busy = false, ml = false, offline = false, foreground = true;
  String message = '';
  String t(String a, String b) => ml ? b : a;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      run(load);
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    foreground = state == AppLifecycleState.resumed;
    if (!foreground) {
      disconnect();
    } else if (tab == 2 && tripId != null) {
      connect();
    } else if (pending.isNotEmpty && !busy) {
      run(syncEdits);
    }
  }

  Future<void> run(Future<void> Function() action) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = '';
    });
    try {
      await action();
    } catch (e) {
      message = e.toString();
    }
    if (mounted) setState(() => busy = false);
  }

  Future<void> load() async {
    db ??= await openDatabase(
      'transit_passenger.db',
      version: 2,
      onCreate: (d, _) async {
        await d.execute(
          'CREATE TABLE cache(id INTEGER PRIMARY KEY, data TEXT NOT NULL)',
        );
        await JourneyCache.upgrade(d);
      },
      onUpgrade: (d, old, version) => JourneyCache.upgrade(d),
    );
    cache = JourneyCache(db!);
    pending = await cache.pending();
    ml = await storage.read(key: 'language') == 'ml';
    api.token = await storage.read(key: 'passenger');
    final previous = await db!.query('cache', where: 'id=2');
    if (previous.isNotEmpty) {
      regular = List<Json>.from(jsonDecode(previous.single['data'] as String));
    }
    try {
      stops = List<Json>.from(
        await cache.fetch('/public/stops', api, () => offline = true),
      );
      await search();
    } catch (e) {
      if (!isNetworkError(e)) rethrow;
      final legacy = await db!.query('cache', where: 'id=1');
      if (legacy.isNotEmpty && stops.isEmpty) {
        stops = List<Json>.from(jsonDecode(legacy.single['data'] as String));
      }
      offline = true;
    }
    await push.start(
      (data) {
        final id = data['trip_id'];
        if (id is String) showTrip(id);
      },
      (token) async {
        if (api.token != null) await registerDevice(token);
      },
    );
    final appLinks = AppLinks();
    links ??= appLinks.uriLinkStream.listen((uri) {
      final ref = referenceFrom(uri);
      if (ref != null) run(() => selectBus({'public_ref': ref}));
    });
    final ref = referenceFrom(await appLinks.getInitialLink());
    if (ref != null) await selectBus({'public_ref': ref});
    if (!offline && pending.isNotEmpty) await syncEdits();
  }

  Future<void> search() async {
    if (pickup != null && pickup == dest) {
      throw StateError(
        t('Choose different stops', 'വ്യത്യസ്ത സ്റ്റോപ്പുകൾ തിരഞ്ഞെടുക്കുക'),
      );
    }
    final params = Uri(
      queryParameters: {
        if (pickup != null) 'pickup_id': pickup,
        if (dest != null) 'destination_id': dest,
      },
    ).query;
    offline = false;
    try {
      services = List<Json>.from(
        await cache.fetch(
          '/public/buses/search?$params',
          api,
          () => offline = true,
        ),
      );
    } catch (e) {
      services = [];
      rethrow;
    }
  }

  Future<void> identity() async {
    api.token ??= await storage.read(key: 'passenger');
    if (api.token != null) return;
    final result = await api.request('/passengers/register', method: 'POST');
    api.token = result['access_token'];
    await storage.write(key: 'passenger', value: api.token);
  }

  Future<void> showTrip(String id) async {
    disconnect();
    try {
      final data = await api.request('/public/trips/$id/status');
      if (!mounted) return;
      setState(() {
        tripId = id;
        selected = {'public_ref': data['public_ref'], 'name': data['route']};
        snapshot = data;
        tab = 2;
      });
      unawaited(connect());
    } catch (e) {
      if (mounted) {
        setState(() {
          tab = 2;
          tripId = null;
          snapshot = null;
          selected = null;
          message = e.toString();
        });
      }
    }
  }

  Future<String> installation() async {
    // Synthetic installation and token exist solely for the fake provider.
    var id = await storage.read(key: 'installation');
    if (id == null) {
      final r = Random.secure();
      final digits = List.generate(
        32,
        (_) => r.nextInt(16).toRadixString(16),
      ).join();
      id =
          '${digits.substring(0, 8)}-${digits.substring(8, 12)}-4${digits.substring(13, 16)}-a${digits.substring(17, 20)}-${digits.substring(20)}';
      await storage.write(key: 'installation', value: id);
    }
    return id;
  }

  Future<void> registerDevice(String token) async {
    await api.request(
      '/passengers/devices',
      method: 'POST',
      body: {'installation_id': await installation(), 'fcm_token': token},
    );
  }

  Future<void> enableAlerts() async {
    await identity();
    final id = await installation();
    final token = livePush ? await push.token() : 'demo-$id';
    if (token == null) {
      await api.request('/passengers/devices/$id', method: 'DELETE');
      throw StateError(
        t(
          'Enable notifications in system settings.',
          'ക്രമീകരണങ്ങളിൽ അറിയിപ്പുകൾ അനുവദിക്കുക.',
        ),
      );
    }
    await registerDevice(token);
    await api.request(
      '/passengers/preferences',
      method: 'PATCH',
      body: {'language': ml ? 'ml' : 'en'},
    );
  }

  Future<void> demoReminder() async {
    await enableAlerts();
    await api.request(
      '/passengers/journeys',
      method: 'POST',
      body: {'trip_id': tripId, 'destination_id': occ},
    );
    message = livePush
        ? t('Reminder saved.', 'ഓർമ്മപ്പെടുത്തൽ സേവ് ചെയ്തു.')
        : t(
            'Demo reminder saved. Delivery is recorded in the fleet console.',
            'ഡെമോ ഓർമ്മപ്പെടുത്തൽ സേവ് ചെയ്തു. സന്ദേശനില ഫ്ലീറ്റ് കൺസോളിൽ കാണാം.',
          );
  }

  Future<void> refreshJourneys() async {
    await identity();
    journeys = await api.list('/passengers/journeys');
    regular = await api.list('/passengers/regular-journeys');
    await db?.insert('cache', {
      'id': 2,
      'data': jsonEncode(regular),
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<void> editJourney(Json service, {Json? existing}) async {
    final itinerary = await cache.fetch(
      '/public/services/${service['service_id']}',
      api,
      () => offline = true,
    );
    if (!mounted) return;
    final prefs = await showDialog<Json>(
      context: context,
      builder: (c) => JourneyEditor(
        stops: List<Json>.from(itinerary['stops']),
        ml: ml,
        existing: existing,
      ),
    );
    if (prefs == null) return;
    const base = '/passengers/regular-journeys';
    final id =
        existing?['id'] ??
        "${service['service_id']}/${prefs['pickup_id']}/${prefs['destination_id']}";
    final body = <String, dynamic>{
      ...prefs,
      if (existing == null)
        'service_id': service['service_id']
      else
        'version': existing['version'],
    };
    final path = existing == null ? base : "$base/$id";
    final method = existing == null ? 'POST' : 'PATCH';
    // Persist before submission so a process exit cannot lose an approved edit.
    await cache.save(
      id,
      path,
      method,
      body,
      service['name'] ??
          service['route'] ??
          t('Regular journey', 'പതിവ് യാത്ര'),
    );
    pending = await cache.pending();
    tab = 1;
    await syncEdits();
  }

  Future<void> syncEdits() async {
    try {
      await enableAlerts();
      for (final edit in await cache.pending()) {
        await api.request(
          edit['path'] as String,
          method: edit['method'] as String,
          body: jsonDecode(edit['body'] as String),
        );
        await cache.discard(edit['id'] as String);
      }
      offline = false;
      await refreshJourneys();
    } catch (e) {
      if (!isNetworkError(e)) rethrow;
      offline = true;
      message = t(
        'Offline. Pending edits will sync when connected.',
        'ഓഫ്‌ലൈൻ. കണക്ഷൻ ലഭിക്കുമ്പോൾ മാറ്റങ്ങൾ അയയ്ക്കും.',
      );
    } finally {
      pending = await cache.pending();
    }
  }

  Future<void> changeJourney(Json j, String action) async {
    final path = '/passengers/regular-journeys/${j['id']}';
    if (action == 'edit') {
      await editJourney(j, existing: j);
      return;
    }
    if (action == 'delete') {
      await api.request(path, method: 'DELETE');
    } else if (action == 'pause') {
      await api.request(
        path,
        method: 'PATCH',
        body: {...j, 'paused': !j['paused']},
      );
    } else {
      await api.request('$path/$action', method: 'POST');
    }
    await refreshJourneys();
  }

  void disconnect() {
    generation++;
    reconnect?.cancel();
    socket?.close();
    socket = null;
  }

  Future<void> connect() async {
    disconnect();
    final version = generation;
    if (tripId == null || tab != 2 || !foreground) return;
    try {
      final uri = Uri.parse(api.base);
      final s = await WebSocket.connect(
        uri
            .replace(
              scheme: uri.scheme == 'https' ? 'wss' : 'ws',
              path: '/ws/public/trips/$tripId',
              query: null,
            )
            .toString(),
      ).timeout(const Duration(seconds: 8));
      if (!mounted || version != generation) {
        await s.close();
        return;
      }
      socket = s;
      await for (final event in s) {
        if (!mounted || version != generation) return;
        setState(() {
          snapshot = jsonDecode(event);
          message = '';
        });
      }
    } catch (e) {
      if (mounted && version == generation) {
        setState(() => message = e.toString());
      }
    }
    if (mounted && version == generation) {
      setState(() => snapshot = null);
      reconnect = Timer(const Duration(seconds: 4), () {
        run(() => selectBus(selected!));
      });
    }
  }

  Future<void> selectBus(Json service) async {
    disconnect();
    selected = service;
    snapshot = null;
    occ = null;
    final bus = await api.request('/public/vehicles/${service['public_ref']}');
    tripId = bus['trip_id'];
    tab = 2;
    if (tripId == null) {
      message = t('No active trip.', 'സജീവ യാത്രയില്ല.');
      return;
    }
    snapshot = await api.request('/public/trips/$tripId/status');
    unawaited(connect());
  }

  void selectTab(int value) {
    if (busy) return;
    disconnect();
    setState(() {
      tab = value;
      message = '';
    });
    if (value == 2 && selected != null) {
      run(() => selectBus(selected!));
    }
    if (value == 1) {
      run(() async {
        await refreshJourneys();
      });
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    disconnect();
    links?.cancel();
    push.dispose();
    api.close();
    db?.close();
    super.dispose();
  }

  Widget stopMenu(String label, String? value, ValueChanged<String?> change) =>
      DropdownButtonFormField<String>(
        key: ValueKey('$label/$value'),
        initialValue: value,
        decoration: InputDecoration(labelText: label),
        isExpanded: true,
        items: [
          DropdownMenuItem(
            value: null,
            child: Text(t('Any stop', 'എല്ലാ സ്റ്റോപ്പുകളും')),
          ),
          for (final s in stops)
            DropdownMenuItem(
              value: s['id'] as String,
              child: Text('${s[ml ? 'name_ml' : 'name']} · ${s['locality']}'),
            ),
        ],
        onChanged: change,
      );
  @override
  Widget build(BuildContext context) {
    final names = [
      t('Find bus', 'ബസ് കണ്ടെത്തുക'),
      t('My journeys', 'എന്റെ യാത്രകൾ'),
      t('Track journey', 'ട്രാക്കിംഗ്'),
      t('Settings', 'ക്രമീകരണങ്ങൾ'),
    ];
    final stations = List<Json>.from(snapshot?['stops'] ?? []);
    final upcoming = stations.where((s) => s['passed'] != true).toList();
    if (!upcoming.any((s) => s['id'] == occ)) occ = null;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Codeless Transit'),
        actions: [
          LanguageButton(ml, () {
            setState(() => ml = !ml);
            run(() async {
              await storage.write(key: 'language', value: ml ? 'ml' : 'en');
              if (api.token != null) {
                await api.request(
                  '/passengers/preferences',
                  method: 'PATCH',
                  body: {'language': ml ? 'ml' : 'en'},
                );
              }
            });
          }),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: tab,
        onDestinationSelected: selectTab,
        destinations: [
          for (final (i, icon) in [
            Icons.search,
            Icons.bookmark_outline,
            Icons.route_outlined,
            Icons.settings_outlined,
          ].indexed)
            NavigationDestination(icon: Icon(icon), label: names[i]),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Text(names[tab], style: Theme.of(context).textTheme.headlineMedium),
            const SizedBox(height: 16),
            if (tab == 0) ...[
              stopMenu(
                t('Pickup', 'കയറുന്ന സ്റ്റോപ്പ്'),
                pickup,
                (v) => setState(() => pickup = v),
              ),
              const SizedBox(height: 12),
              stopMenu(
                t('Destination', 'ഇറങ്ങുന്ന സ്റ്റോപ്പ്'),
                dest,
                (v) => setState(() => dest = v),
              ),
              FilledButton(
                onPressed: busy
                    ? null
                    : () => run(stops.isEmpty ? load : search),
                child: Text(names[0]),
              ),
              if (offline)
                Text(
                  t(
                    'Offline · cached stops',
                    'ഓഫ്‌ലൈൻ · സേവ് ചെയ്ത സ്റ്റോപ്പുകൾ',
                  ),
                ),
              if (!busy && services.isEmpty)
                Text(t('No matching services.', 'സർവീസുകൾ ലഭ്യമല്ല.')),
              OutlinedButton.icon(
                onPressed: busy
                    ? null
                    : () => run(() async {
                        final ref = await Navigator.push<String>(
                          context,
                          MaterialPageRoute(builder: (_) => const ScanBus()),
                        );
                        if (ref != null) await selectBus({'public_ref': ref});
                        if (!offline && pending.isNotEmpty) await syncEdits();
                      }),
                icon: const Icon(Icons.qr_code_scanner),
                label: Text(t('Scan bus QR', 'ബസ് QR സ്കാൻ ചെയ്യുക')),
              ),
              for (final s in services)
                Card(
                  child: ListTile(
                    title: Text(s['name']),
                    subtitle: Text(
                      "${s['operator']} · ${s['departure']} IST · ${offline ? t('Cached timetable', 'സേവ് ചെയ്ത സമയക്രമം') : s['status']}",
                    ),
                    trailing: IconButton(
                      tooltip: t(
                        "Save regular journey",
                        "പതിവ് യാത്ര സേവ് ചെയ്യുക",
                      ),
                      icon: const Icon(Icons.bookmark_add_outlined),
                      onPressed: busy ? null : () => run(() => editJourney(s)),
                    ),
                    onTap: busy ? null : () => run(() => selectBus(s)),
                  ),
                ),
            ],
            if (tab == 1) ...[
              if (pending.isNotEmpty) ...[
                for (final edit in pending)
                  ListTile(
                    title: Text(edit['label'] as String),
                    subtitle: Text(t('Pending sync', 'അയയ്ക്കാൻ ബാക്കി')),
                    trailing: IconButton(
                      tooltip: t('Discard pending edit', 'മാറ്റം ഒഴിവാക്കുക'),
                      icon: const Icon(Icons.clear),
                      onPressed: busy
                          ? null
                          : () => run(() async {
                              await cache.discard(edit['id'] as String);
                              pending = await cache.pending();
                              await refreshJourneys();
                            }),
                    ),
                  ),
                OutlinedButton(
                  onPressed: busy ? null : () => run(syncEdits),
                  child: Text(t('Retry sync', 'വീണ്ടും അയയ്ക്കുക')),
                ),
              ],
              for (final j in regular)
                ListTile(
                  title: Text("${j['pickup']} → ${j['destination']}"),
                  subtitle: Text(
                    "${j['route']} · ${j['paused'] ? t('Paused', 'താൽക്കാലികമായി നിർത്തി') : j['daily_state'] ?? t('Scheduled', 'ഷെഡ്യൂൾ ചെയ്തു')}",
                  ),
                  trailing: PopupMenuButton<String>(
                    onSelected: (s) => run(() => changeJourney(j, s)),
                    itemBuilder: (_) => [
                      for (final entry in {
                        'edit': t('Edit', 'തിരുത്തുക'),
                        'pause': j['paused']
                            ? t('Resume', 'പുനരാരംഭിക്കുക')
                            : t('Pause', 'നിർത്തുക'),
                        'skip-today': t('Skip today', 'ഇന്ന് ഒഴിവാക്കുക'),
                        if (j['trip_id'] != null)
                          'confirm': t(
                            'Confirm travel',
                            'യാത്ര സ്ഥിരീകരിക്കുക',
                          ),
                        'delete': t('Delete', 'ഇല്ലാതാക്കുക'),
                      }.entries)
                        PopupMenuItem(
                          value: entry.key,
                          child: Text(entry.value),
                        ),
                    ],
                  ),
                  onTap: () => run(() => selectBus(j)),
                ),
              if (journeys.isEmpty && regular.isEmpty)
                Text(
                  t(
                    'No active destination reminders.',
                    'സജീവ ഓർമ്മപ്പെടുത്തലുകൾ ഇല്ല.',
                  ),
                ),
              for (final j in journeys)
                ListTile(
                  title: Text(j['destination']),
                  subtitle: Text(j['label']),
                  trailing: IconButton(
                    icon: const Icon(Icons.clear),
                    tooltip: t('Cancel reminder', 'റദ്ദാക്കുക'),
                    onPressed: () => run(() async {
                      await api.request(
                        '/passengers/journeys/${j['id']}',
                        method: 'DELETE',
                      );
                      await refreshJourneys();
                    }),
                  ),
                  onTap: () => run(() => selectBus(j)),
                ),
            ],
            if (tab == 2) ...[
              if (selected == null)
                Text(
                  t(
                    'Select a bus to track its trip.',
                    'ട്രാക്ക് ചെയ്യാൻ ബസ് തിരഞ്ഞെടുക്കുക.',
                  ),
                ),
              if (selected != null)
                Text(selected?['name'] ?? selected?['label'] ?? ''),
              if (snapshot != null) ...[
                Text(
                  "${snapshot!['status']} · ${snapshot!['last_updated_at'] ?? t('Awaiting GPS', 'GPS കാത്തിരിക്കുന്നു')}",
                ),
                if (const String.fromEnvironment('MAP_STYLE_URL').isNotEmpty &&
                    snapshot!['latitude'] != null)
                  SizedBox(
                    height: 230,
                    child: TripMap(
                      route: snapshot!['coordinates'],
                      position: LatLng(
                        snapshot!['latitude'],
                        snapshot!['longitude'],
                      ),
                      key: ValueKey(tripId),
                    ),
                  ),
                for (final s in stations)
                  ListTile(
                    leading: Icon(
                      s['passed'] == true ? Icons.check : Icons.trip_origin,
                    ),
                    title: Text(s[ml ? 'name_ml' : 'name']),
                    trailing: s['eta_seconds'] == null
                        ? null
                        : Text('~${(s['eta_seconds'] / 60).ceil()} min'),
                  ),
                if (upcoming.isNotEmpty)
                  DropdownButtonFormField<String>(
                    key: ValueKey(occ),
                    initialValue: occ,
                    decoration: InputDecoration(
                      labelText: t(
                        'Reminder destination',
                        'ഓർമ്മപ്പെടുത്തേണ്ട സ്റ്റോപ്പ്',
                      ),
                    ),
                    items: [
                      for (final s in upcoming)
                        DropdownMenuItem(
                          value: s['id'] as String,
                          child: Text(s[ml ? 'name_ml' : 'name']),
                        ),
                    ],
                    onChanged: (v) => setState(() => occ = v),
                  ),
                FilledButton(
                  onPressed: busy || occ == null
                      ? null
                      : () => run(demoReminder),
                  child: Text(
                    t(
                      livePush ? 'Save reminder' : 'Save demo reminder',
                      'ഡെമോ ഓർമ്മപ്പെടുത്തൽ സേവ് ചെയ്യുക',
                    ),
                  ),
                ),
              ],
            ],
            if (tab == 3) ...[
              Text(
                t(
                  livePush ? 'Notifications use Firebase Cloud Messaging.' : 'This installation uses local demo notifications. No phone number or passenger location is collected.',
                  'ഈ പതിപ്പിൽ ഡെമോ സന്ദേശങ്ങളാണ്. ഫോൺ നമ്പറോ യാത്രക്കാരുടെ സ്ഥാനമോ ശേഖരിക്കുന്നില്ല.',
                ),
              ),
              OutlinedButton(
                onPressed: busy
                    ? null
                    : () => run(() async {
                        final confirm = await showDialog<bool>(
                          context: context,
                          builder: (c) => AlertDialog(
                            title: Text(
                              t(
                                'Delete your account and reminders?',
                                'അക്കൗണ്ടും ഓർമ്മപ്പെടുത്തലുകളും ഇല്ലാതാക്കണോ?',
                              ),
                            ),
                            actions: [
                              TextButton(
                                onPressed: () => Navigator.pop(c, false),
                                child: Text(t('Cancel', 'റദ്ദാക്കുക')),
                              ),
                              TextButton(
                                onPressed: () => Navigator.pop(c, true),
                                child: Text(t('Delete', 'ഇല്ലാതാക്കുക')),
                              ),
                            ],
                          ),
                        );
                        if (confirm != true) return;
                        api.token ??= await storage.read(key: 'passenger');
                        if (api.token != null) {
                          await api.request(
                            '/passengers/account',
                            method: 'DELETE',
                          );
                        }
                        await storage.deleteAll();
                        api.token = null;
                        journeys = [];
                        regular = [];
                        await db?.delete('cache', where: 'id=2');
                        await db?.delete('pending_edits');
                        pending = [];
                        message = t(
                          'Account cleared.',
                          'അക്കൗണ്ട് നീക്കം ചെയ്തു.',
                        );
                      }),
                child: Text(t('Delete account', 'അക്കൗണ്ട് ഇല്ലാതാക്കുക')),
              ),
            ],
            if (busy) const LinearProgressIndicator(),
            if (message.isNotEmpty) Text(message),
          ],
        ),
      ),
    );
  }
}
