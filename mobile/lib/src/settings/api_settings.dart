import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Build-time default: `flutter build apk --dart-define=API_BASE_URL=...`.
/// Without it the Android emulator reaches the host machine via 10.0.2.2.
const String defaultApiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8000',
);

const String _prefsKey = 'api_base_url';

/// Provided in `main()` (and in tests) via `overrideWithValue`.
final sharedPreferencesProvider = Provider<SharedPreferences>(
  (ref) => throw UnimplementedError('sharedPreferencesProvider not overridden'),
);

/// Returns a normalized base URL (no trailing slash) or `null` if [input]
/// is not an absolute http(s) URL with a host.
String? normalizeApiBaseUrl(String input) {
  final trimmed = input.trim();
  final uri = Uri.tryParse(trimmed);
  if (uri == null ||
      !(uri.scheme == 'http' || uri.scheme == 'https') ||
      uri.host.isEmpty ||
      uri.hasQuery ||
      uri.hasFragment) {
    return null;
  }
  return trimmed.replaceAll(RegExp(r'/+$'), '');
}

/// The API base URL the app talks to. A value saved on the settings screen
/// wins over the build-time default.
class ApiBaseUrlNotifier extends Notifier<String> {
  @override
  String build() {
    final saved = ref.read(sharedPreferencesProvider).getString(_prefsKey);
    return saved ?? defaultApiBaseUrl;
  }

  /// Saves [input] if valid. Returns false (and changes nothing) otherwise.
  Future<bool> save(String input) async {
    final normalized = normalizeApiBaseUrl(input);
    if (normalized == null) return false;
    await ref.read(sharedPreferencesProvider).setString(_prefsKey, normalized);
    state = normalized;
    return true;
  }

  /// Forgets the saved value and returns to the build-time default.
  Future<void> reset() async {
    await ref.read(sharedPreferencesProvider).remove(_prefsKey);
    state = defaultApiBaseUrl;
  }
}

final apiBaseUrlProvider = NotifierProvider<ApiBaseUrlNotifier, String>(
  ApiBaseUrlNotifier.new,
);
