import 'dart:typed_data';

import 'package:fixflow_technician/src/app.dart';
import 'package:fixflow_technician/src/auth/token_store.dart';
import 'package:fixflow_technician/src/core/api_client.dart';
import 'package:fixflow_technician/src/core/time_format.dart';
import 'package:fixflow_technician/src/photos/photo_source.dart';
import 'package:fixflow_technician/src/settings/api_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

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

class Harness {
  Harness(this.api, this.tokens, this.photos);

  final FakeApi api;
  final MemoryTokenStore tokens;
  final FakePhotoSource photos;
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
}) async {
  initTimeZones();
  SharedPreferences.setMockInitialValues(prefs);
  final sharedPrefs = await SharedPreferences.getInstance();
  final tokens = MemoryTokenStore(token);
  final photos = FakePhotoSource();
  await tester.pumpWidget(
    ProviderScope(
      retry: (_, _) => null,
      overrides: [
        sharedPreferencesProvider.overrideWithValue(sharedPrefs),
        httpAdapterProvider.overrideWithValue(api),
        tokenStoreProvider.overrideWithValue(tokens),
        photoSourceProvider.overrideWithValue(photos),
      ],
      child: const FixFlowApp(),
    ),
  );
  await tester.pumpAndSettle();
  return Harness(api, tokens, photos);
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
