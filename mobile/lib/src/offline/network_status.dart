import 'dart:async';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/health.dart';
import '../core/api_client.dart';

/// Is there any network interface at all (Wi-Fi, mobile, ethernet)?
/// Behind an interface so tests can switch "airplane mode" on and off.
abstract interface class ConnectivitySource {
  Future<bool> hasNetwork();
  Stream<bool> get changes;
}

class PluginConnectivitySource implements ConnectivitySource {
  final _plugin = Connectivity();

  static bool _any(List<ConnectivityResult> r) =>
      r.any((c) => c != ConnectivityResult.none);

  @override
  Future<bool> hasNetwork() async => _any(await _plugin.checkConnectivity());

  @override
  Stream<bool> get changes => _plugin.onConnectivityChanged.map(_any);
}

final connectivitySourceProvider = Provider<ConnectivitySource>(
  (ref) => PluginConnectivitySource(),
);

/// While offline, the server is probed this often. Null = no timer (tests
/// drive the state explicitly).
final offlineProbeIntervalProvider = Provider<Duration?>(
  (ref) => const Duration(seconds: 15),
);

class NetworkStatus {
  const NetworkStatus({required this.online});

  /// The API answered recently. "Wi-Fi connected" alone is not enough:
  /// the server must answer `GET /health/ready`.
  final bool online;
}

/// Online/offline as the app understands it: an interface is up AND the API
/// answers. Any network failure of a real call also switches to offline.
class NetworkStatusController extends Notifier<NetworkStatus> {
  Timer? _timer;
  bool _probing = false;

  @override
  NetworkStatus build() {
    final source = ref.watch(connectivitySourceProvider);
    final sub = source.changes.listen((up) {
      if (up) {
        unawaited(probe());
      } else {
        _set(false);
      }
    });
    ref.onDispose(() {
      sub.cancel();
      _timer?.cancel();
    });
    // Optimistic until the first answer: a failing call flips it anyway.
    Future.microtask(probe);
    return const NetworkStatus(online: true);
  }

  /// Checks the interface and the API. Returns the new state.
  Future<bool> probe() async {
    if (_probing) return state.online;
    _probing = true;
    try {
      final up = await ref.read(connectivitySourceProvider).hasNetwork();
      if (!ref.mounted) return false;
      final ready =
          up && await checkReadiness(ref.read(dioProvider)) is ApiReady;
      if (!ref.mounted) return false;
      _set(ready);
      return ready;
    } finally {
      _probing = false;
    }
  }

  /// A real API call got an answer.
  void reportOnline() => _set(true);

  /// A real API call could not reach the server.
  void reportOffline() => _set(false);

  void _set(bool online) {
    if (!ref.mounted) return;
    if (online) {
      _timer?.cancel();
      _timer = null;
    } else {
      final every = ref.read(offlineProbeIntervalProvider);
      if (every != null && _timer == null) {
        _timer = Timer.periodic(every, (_) => probe());
      }
    }
    if (state.online != online) state = NetworkStatus(online: online);
  }
}

final networkStatusProvider =
    NotifierProvider<NetworkStatusController, NetworkStatus>(
      NetworkStatusController.new,
    );
