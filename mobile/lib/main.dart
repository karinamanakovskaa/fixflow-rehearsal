import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';

import 'src/app.dart';
import 'src/core/time_format.dart';
import 'src/offline/local_db.dart';
import 'src/settings/api_settings.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  initTimeZones();
  final prefs = await SharedPreferences.getInstance();
  // The offline cache and outbox live in the app's private storage.
  final db = await openLocalDatabase(
    databaseFactory,
    p.join(await getDatabasesPath(), 'fixflow.db'),
  );
  final docs = await getApplicationDocumentsDirectory();
  runApp(
    ProviderScope(
      // Failed loads are shown with a "Try again" button instead of being
      // retried silently in the background.
      retry: (_, _) => null,
      overrides: [
        sharedPreferencesProvider.overrideWithValue(prefs),
        localDatabaseProvider.overrideWithValue(db),
        outboxPhotoDirProvider.overrideWithValue(
          p.join(docs.path, 'outbox_photos'),
        ),
      ],
      child: const FixFlowApp(),
    ),
  );
}
