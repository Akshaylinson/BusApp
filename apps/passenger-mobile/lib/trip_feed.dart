import 'dart:async';

import 'package:transit_api/transit_api.dart';

/// One subscription per visible trip, with one status read per outage.
class TripFeed {
  final TransitApi api;
  final String trip;
  final void Function(Json? snapshot, bool reconnecting, bool ended) update;
  StreamSubscription<Json>? _subscription;
  Timer? _retry, _expire, _watchdog;
  int _delay = 1;
  bool _closed = false, _outage = false;
  int _epoch = 0;

  TripFeed(this.api, this.trip, this.update);

  void start() {
    if (_closed) return;
    _watch();
    _subscription = api
        .publicTrip(trip)
        .listen(
          (frame) {
            if (_closed) return;
            _watch();
            _epoch++;
            _expire?.cancel();
            _outage = false;
            _delay = 1;
            update(frame, false, false);
          },
          onError: (Object error) => _lost(),
          onDone: _lost,
        );
  }

  void _watch() {
    _watchdog?.cancel();
    _watchdog = Timer(const Duration(seconds: 25), _lost);
  }

  void _lost() {
    if (_closed) return;
    _watchdog?.cancel();
    unawaited(_subscription?.cancel());
    _retry = Timer(Duration(seconds: _delay), start);
    _delay = (_delay * 2).clamp(1, 30);
    if (!_outage) {
      _outage = true;
      update(null, true, false);
      unawaited(_fallback(_epoch));
    }
  }

  Future<void> _fallback(int epoch) async {
    try {
      final data = await api.request('/public/trips/$trip/status') as Json;
      if (_closed || epoch != _epoch) return;
      update(data, true, false);
      // A disconnected client must not keep a position indefinitely.
      _expire = Timer(
        const Duration(seconds: 30),
        () => update(null, true, false),
      );
    } on TransitException catch (e) {
      if (!_closed && epoch == _epoch && [403, 404].contains(e.status)) {
        dispose();
        update(null, false, true);
      }
    } catch (_) {
      // Network remains unavailable. Only the socket will retry.
    }
  }

  void dispose() {
    _closed = true;
    _watchdog?.cancel();
    _retry?.cancel();
    _expire?.cancel();
    unawaited(_subscription?.cancel());
  }
}
