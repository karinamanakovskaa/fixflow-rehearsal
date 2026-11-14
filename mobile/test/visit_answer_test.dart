import 'package:fixflow_technician/src/jobs/job_models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'support/fixtures.dart';
import 'support/harness.dart';

/// Phase 14: the technician sees the customer's answer to the planned visit.
void main() {
  Map<String, Object?> withAnswer(Map<String, Object?>? answer) {
    final detail = jobDetail(status: 'SCHEDULED', allowed: []);
    final visit = Map<String, Object?>.from(
      detail['current_assignment']! as Map<String, Object?>,
    )..['customer_response'] = answer;
    return detail..['current_assignment'] = visit;
  }

  testWidgets('a confirmed visit says so on the job card', (tester) async {
    final api = signedInApi()
      ..reply(
        'GET /requests/$jobId',
        200,
        withAnswer({
          'response': 'CONFIRMED',
          'responded_at': '2026-11-14T10:00:00Z',
          'window_start_at': null,
          'window_end_at': null,
          'comment': null,
        }),
      );
    await pumpApp(tester, api, token: testToken);
    await openJob(tester);

    expect(find.byKey(const Key('visit-response')), findsOneWidget);
    expect(find.text('Visit confirmed by customer'), findsOneWidget);
    expect(find.textContaining('reschedule'), findsNothing);
  });

  testWidgets('a reschedule request shows the wished window and to wait', (
    tester,
  ) async {
    final api = signedInApi()
      ..reply(
        'GET /requests/$jobId',
        200,
        withAnswer({
          'response': 'CANNOT_ATTEND',
          'responded_at': '2026-11-14T10:00:00Z',
          // Tue 17 Nov, 14:00–17:00 in Asia/Bishkek (UTC+6).
          'window_start_at': '2026-11-17T08:00:00Z',
          'window_end_at': '2026-11-17T11:00:00Z',
          'comment': 'Nobody has the key in the morning',
        }),
      );
    await pumpApp(tester, api, token: testToken);
    await openJob(tester);

    expect(
      find.text('Customer asks to reschedule: Tue 17 Nov, 14:00–17:00'),
      findsOneWidget,
    );
    expect(
      find.text('Wait for a new time from the dispatcher.'),
      findsOneWidget,
    );
    expect(find.text('“Nobody has the key in the morning”'), findsOneWidget);
    // The planned visit itself is still shown once.
    expect(find.text('Mon 16 Nov, 10:00–12:00'), findsOneWidget);
  });

  testWidgets('no answer, no line', (tester) async {
    final api = signedInApi()
      ..reply('GET /requests/$jobId', 200, withAnswer(null));
    await pumpApp(tester, api, token: testToken);
    await openJob(tester);
    expect(find.byKey(const Key('visit-response')), findsNothing);
  });

  test('older cached JSON without the field still parses', () {
    final detail = jobDetail(status: 'SCHEDULED');
    final visit = JobDetail.fromJson(detail).visit;
    expect(visit, isNotNull);
    expect(visit!.customerAnswer, isNull);
  });
}
