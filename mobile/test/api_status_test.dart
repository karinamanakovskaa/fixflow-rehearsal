import 'package:fixflow_technician/src/settings/api_settings.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';

/// The API status card on the login screen and the API address settings
/// (MOB-09). Phase 1b had these on the home screen.
void main() {
  FakeApi health(int status, [Object? body]) =>
      FakeApi()..reply('GET /health/ready', status, body);

  testWidgets('shows "API ready" when /health/ready answers 200 ok', (
    tester,
  ) async {
    final h = await pumpApp(
      tester,
      health(200, {'status': 'ok', 'database': 'ok'}),
    );

    expect(find.text('FixFlow Technician'), findsOneWidget);
    expect(find.text('API ready'), findsOneWidget);
    expect(find.text('API not ready'), findsNothing);
    expect(
      h.api.calls.single.uri.toString(),
      'http://10.0.2.2:8000/api/v1/health/ready',
      reason: 'no saved token: nothing but the probe is called',
    );
  });

  testWidgets('shows "API not ready" with the error code on HTTP 503', (
    tester,
  ) async {
    await pumpApp(
      tester,
      FakeApi()..on(
        'GET /health/ready',
        (_) => FakeReply.error(503, 'DB_UNAVAILABLE'),
      ),
    );

    expect(find.text('API not ready'), findsOneWidget);
    expect(find.text('HTTP 503: DB_UNAVAILABLE'), findsOneWidget);
    expect(find.text('API ready'), findsNothing);
  });

  testWidgets('shows "API not ready" when the server cannot be reached', (
    tester,
  ) async {
    await pumpApp(tester, FakeApi()..offline = true);

    expect(find.text('API not ready'), findsOneWidget);
    expect(find.text('Cannot connect to the API'), findsOneWidget);
  });

  testWidgets('"Check again" re-runs the probe and shows the new result', (
    tester,
  ) async {
    final api = health(503, {});
    await pumpApp(tester, api);
    expect(find.text('API not ready'), findsOneWidget);

    api.reply('GET /health/ready', 200, {'status': 'ok', 'database': 'ok'});
    await tester.tap(find.byKey(const Key('check-again')));
    await tester.pumpAndSettle();

    expect(find.text('API ready'), findsOneWidget);
    expect(api.callsTo('GET /health/ready'), hasLength(2));
  });

  testWidgets(
    'settings: invalid URL is rejected, valid URL is saved and used',
    (tester) async {
      final api = health(200, {'status': 'ok', 'database': 'ok'});
      await pumpApp(tester, api);

      await tester.tap(find.byKey(const Key('open-settings')));
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const Key('api-url-field')),
        'not a url',
      );
      await tester.tap(find.byKey(const Key('save-api-url')));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Enter an http:// or https:// URL'),
        findsOneWidget,
      );

      await tester.enterText(
        find.byKey(const Key('api-url-field')),
        'http://localhost:8000/',
      );
      await tester.tap(find.byKey(const Key('save-api-url')));
      await tester.pumpAndSettle();

      // Back on the login screen; the probe went to the new address.
      expect(find.text('API: http://localhost:8000'), findsOneWidget);
      expect(
        api.calls.last.uri.toString(),
        'http://localhost:8000/api/v1/health/ready',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('api_base_url'), 'http://localhost:8000');
    },
  );

  test('normalizeApiBaseUrl accepts http(s) with host only', () {
    expect(
      normalizeApiBaseUrl(' http://10.0.2.2:8000/ '),
      'http://10.0.2.2:8000',
    );
    expect(
      normalizeApiBaseUrl('https://api.example.test'),
      'https://api.example.test',
    );
    expect(normalizeApiBaseUrl('10.0.2.2:8000'), isNull);
    expect(normalizeApiBaseUrl('ftp://host'), isNull);
    expect(normalizeApiBaseUrl('http://'), isNull);
    expect(normalizeApiBaseUrl(''), isNull);
  });
}
