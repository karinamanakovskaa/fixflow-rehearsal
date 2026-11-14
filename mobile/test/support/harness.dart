import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:fixflow_technician/src/app.dart';
import 'package:fixflow_technician/src/auth/token_store.dart';
import 'package:fixflow_technician/src/core/api_client.dart';
import 'package:fixflow_technician/src/core/time_format.dart';
import 'package:fixflow_technician/src/offline/local_db.dart';
import 'package:fixflow_technician/src/offline/network_status.dart';
import 'package:fixflow_technician/src/photos/photo_source.dart';
import 'package:fixflow_technician/src/settings/api_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'fake_api.dart';
import 'fixtures.dart';

class FakePhotoSource implements PhotoSource {
  int picks = 0;
  bool cancel = false;

  @override
  Future<PickedPhoto?> pick(PhotoOrigin origin) async {
    picks++;
    if (cancel) return null;
    return PickedPhoto(
      bytes: Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xD9]),
      fileName: 'work.jpg',
    );
  }
}

/// "Airplane mode" for tests: no interface at all.
class FakeConnectivity implements ConnectivitySource {
  bool up = true;
  final _changes = StreamController<bool>.broadcast();

  void set(bool value) {
    up = value;
    _changes.add(value);
  }

  @override
  Future<bool> hasNetwork() async => up;

  @override
  Stream<bool> get changes => _changes.stream;
}

class Harness {
  Harness(this.api, this.tokens, this.photos, this.net, this.db, this.photoDir);

  final FakeApi api;
  final MemoryTokenStore tokens;
  final FakePhotoSource photos;
  final FakeConnectivity net;

  /// The phone's SQLite database; pass it to the next [pumpApp] to simulate
  /// an app restart (new process, same storage).
  final Database db;
  final String photoDir;

  Future<void> goOffline(WidgetTester tester) async {
    api.offline = true;
    net.set(false);
    await tester.pumpAndSettle();
  }

  Future<void> goOnline(WidgetTester tester) async {
    api.offline = false;
    net.set(true);
    await tester.pumpAndSettle();
  }
}

/// A fresh in-memory database (sqflite_common_ffi, no isolate, so it works
/// inside `testWidgets`).
Future<Database> openTestDatabase() async {
  final db = await openLocalDatabase(
    databaseFactoryFfiNoIsolate,
    inMemoryDatabasePath,
  );
  addTearDown(db.close);
  return db;
}

/// A temporary folder inside `mobile/.dart_tool` (git-ignored; nothing is
/// written outside the project).
String testTempDir(String prefix) {
  final base = Directory('.dart_tool/test_tmp')..createSync(recursive: true);
  final dir = base.createTempSync(prefix);
  addTearDown(() {
    if (dir.existsSync()) dir.deleteSync(recursive: true);
  });
  return dir.path;
}

/// A backend that answers the calls every signed-in screen makes.
FakeApi signedInApi({Map<String, Object?>? me}) {
  final api = FakeApi()
    ..reply('GET /health/ready', 200, {'status': 'ok', 'database': 'ok'})
    ..reply('GET /me', 200, me ?? meJson())
    ..reply('GET /requests', 200, page([jobSummary()]))
    ..reply('GET /requests/$jobId', 200, jobDetail())
    ..reply('GET /requests/$jobId/estimates', 200, page([]))
    ..reply('GET /requests/$jobId/notes', 200, page([]))
    ..reply('GET /requests/$jobId/materials', 200, page([]))
    ..reply('GET /notifications', 200, {...page([]), 'unread_count': 0})
    ..reply('GET /schedule', 200, schedule())
    ..reply('POST /auth/logout', 204);
  return api;
}

/// Starts the whole app against [api]. With [token] the app restores that
/// session (`GET /me`), otherwise it starts on the login screen.
Future<Harness> pumpApp(
  WidgetTester tester,
  FakeApi api, {
  String? token,
  Map<String, Object> prefs = const {},
  Harness? restartOf,
  bool online = true,
}) async {
  initTimeZones();
  // A restart keeps what the phone stored: preferences, database, files.
  if (restartOf == null) SharedPreferences.setMockInitialValues(prefs);
  final sharedPrefs = await SharedPreferences.getInstance();
  final tokens = restartOf?.tokens ?? MemoryTokenStore(token);
  final photos = FakePhotoSource();
  // A test may also switch the fake server off before starting the app.
  if (!online) api.offline = true;
  final net = FakeConnectivity()..up = online && !api.offline;
  final db = restartOf?.db ?? await openTestDatabase();
  final photoDir = restartOf?.photoDir ?? testTempDir('outbox');
  // A new process: the previous widget tree (and its providers) is gone.
  if (restartOf != null) {
    await tester.pumpWidget(const SizedBox());
    await tester.pumpAndSettle();
  }
  await tester.pumpWidget(
    ProviderScope(
      key: UniqueKey(),
      retry: (_, _) => null,
      overrides: [
        sharedPreferencesProvider.overrideWithValue(sharedPrefs),
        httpAdapterProvider.overrideWithValue(api),
        tokenStoreProvider.overrideWithValue(tokens),
        photoSourceProvider.overrideWithValue(photos),
        localDatabaseProvider.overrideWithValue(db),
        outboxPhotoDirProvider.overrideWithValue(photoDir),
        connectivitySourceProvider.overrideWithValue(net),
        offlineProbeIntervalProvider.overrideWithValue(null),
      ],
      child: const FixFlowApp(),
    ),
  );
  await tester.pumpAndSettle();
  return Harness(api, tokens, photos, net, db, photoDir);
}

/// Taps something that may be below the fold of a scrolling list.
Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> openJob(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('job-$jobId')));
  await tester.pumpAndSettle();
}

/// Scroll the job detail list (in 100 px steps, without a fling that could
/// jump over a short card) until [finder] is built, then make it visible.
Future<void> scrollJobTo(WidgetTester tester, Finder finder) async {
  final scrollable = find.descendant(
    of: find.byKey(const Key('job-detail')),
    matching: find.byType(Scrollable),
  );
  final position = tester.state<ScrollableState>(scrollable.first).position;
  for (var pass = 0; pass < 2 && finder.evaluate().isEmpty; pass++) {
    if (pass == 1) position.jumpTo(0); // it may be above: search from the top
    while (finder.evaluate().isEmpty &&
        position.pixels < position.maxScrollExtent) {
      position.jumpTo(
        (position.pixels + 100).clamp(0, position.maxScrollExtent).toDouble(),
      );
      await tester.pump();
    }
  }
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
}
