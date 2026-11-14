import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'src/app.dart';
import 'src/core/time_format.dart';
import 'src/settings/api_settings.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  initTimeZones();
  final prefs = await SharedPreferences.getInstance();
  runApp(
    ProviderScope(
      // Failed loads are shown with a "Try again" button instead of being
      // retried silently in the background.
      retry: (_, _) => null,
      overrides: [sharedPreferencesProvider.overrideWithValue(prefs)],
      child: const FixFlowApp(),
    ),
  );
}
