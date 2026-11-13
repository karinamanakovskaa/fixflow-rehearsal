import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:fixflow_technician/src/api/api_client.dart';
import 'package:fixflow_technician/src/app.dart';
import 'package:fixflow_technician/src/settings/api_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Answers every request with a canned status/body and records the URLs,
/// so no real network is touched.
class FakeAdapter implements HttpClientAdapter {
  FakeAdapter(this.statusCode, this.body);

  int statusCode;
  Map<String, Object?>? body;
  bool failConnection = false;
  final List<Uri> requested = [];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requested.add(options.uri);
    if (failConnection) {
      throw DioException.connectionError(
        requestOptions: options,
        reason: 'connection refused',
      );
    }
    return ResponseBody.fromString(
      jsonEncode(body),
      statusCode,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Future<FakeAdapter> pumpApp(
  WidgetTester tester, {
  required int status,
  Map<String, Object?>? body,
  bool failConnection = false,
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final adapter = FakeAdapter(status, body)..failConnection = failConnection;
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        sharedPreferencesProvider.overrideWithValue(prefs),
        // Same wiring as the real dioProvider, but with the fake adapter.
        dioProvider.overrideWith((ref) {
          final baseUrl = ref.watch(apiBaseUrlProvider);
          return Dio(BaseOptions(baseUrl: '$baseUrl/api/v1'))
            ..httpClientAdapter = adapter;
        }),
      ],
      child: const FixFlowApp(),
    ),
  );
  await tester.pumpAndSettle();
  return adapter;
}

void main() {
  testWidgets('shows "API ready" when /health/ready answers 200 ok', (
    tester,
  ) async {
    final adapter = await pumpApp(
      tester,
      status: 200,
      body: {'status': 'ok', 'database': 'ok'},
    );

    expect(find.text('FixFlow Technician'), findsOneWidget);
    expect(find.text('API ready'), findsOneWidget);
    expect(find.text('API not ready'), findsNothing);
    expect(
      adapter.requested.single.toString(),
      'http://10.0.2.2:8000/api/v1/health/ready',
    );
  });

  testWidgets('shows "API not ready" with the error code on HTTP 503', (
    tester,
  ) async {
    await pumpApp(
      tester,
      status: 503,
      body: {
        'error': {
          'code': 'DB_UNAVAILABLE',
          'message': 'Database is not reachable',
          'details': <String, Object?>{},
          'request_id': 'r1',
        },
      },
    );

    expect(find.text('API not ready'), findsOneWidget);
    expect(find.text('HTTP 503: DB_UNAVAILABLE'), findsOneWidget);
    expect(find.text('API ready'), findsNothing);
  });

  testWidgets('shows "API not ready" when the server cannot be reached', (
    tester,
  ) async {
    await pumpApp(tester, status: 200, failConnection: true);

    expect(find.text('API not ready'), findsOneWidget);
    expect(find.text('Cannot connect to the API'), findsOneWidget);
  });

  testWidgets('"Check again" re-runs the probe and shows the new result', (
    tester,
  ) async {
    final adapter = await pumpApp(tester, status: 503, body: {});
    expect(find.text('API not ready'), findsOneWidget);

    adapter
      ..statusCode = 200
      ..body = {'status': 'ok', 'database': 'ok'};
    await tester.tap(find.byKey(const Key('check-again')));
    await tester.pumpAndSettle();

    expect(find.text('API ready'), findsOneWidget);
    expect(adapter.requested, hasLength(2));
  });

  testWidgets(
    'settings: invalid URL is rejected, valid URL is saved and used',
    (tester) async {
      final adapter = await pumpApp(
        tester,
        status: 200,
        body: {'status': 'ok', 'database': 'ok'},
      );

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

      // Back on the home screen; the probe went to the new address.
      expect(find.text('API: http://localhost:8000'), findsOneWidget);
      expect(
        adapter.requested.last.toString(),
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
