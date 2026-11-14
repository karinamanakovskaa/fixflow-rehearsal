import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'support/fake_api.dart';
import 'support/fixtures.dart';
import 'support/harness.dart';

/// MOB-01 job list/detail/actions, MOB-02 detail fields, MOB-03 states.
void main() {
  group('job list states', () {
    testWidgets('empty list says so', (tester) async {
      final api = signedInApi()..reply('GET /requests', 200, page([]));
      await pumpApp(tester, api, token: testToken);

      expect(find.byKey(const Key('state-empty')), findsOneWidget);
      expect(find.text('No open jobs'), findsOneWidget);
    });

    testWidgets('server error shows the error and "Try again" reloads', (
      tester,
    ) async {
      final api = signedInApi()
        ..on('GET /requests', (_) => FakeReply.error(500, 'INTERNAL_ERROR'));
      await pumpApp(tester, api, token: testToken);

      expect(find.byKey(const Key('state-error')), findsOneWidget);
      expect(find.textContaining('Server error (HTTP 500)'), findsOneWidget);
      expect(find.textContaining('req-test'), findsOneWidget);

      api.reply('GET /requests', 200, page([jobSummary()]));
      await tester.tap(find.byKey(const Key('state-action')));
      await tester.pumpAndSettle();
      expect(find.text('Server room AC drips water'), findsOneWidget);
    });

    testWidgets('403 shows "No access", not an empty list', (tester) async {
      final api = signedInApi()
        ..on('GET /requests', (_) => FakeReply.error(403, 'FORBIDDEN_ROLE'));
      await pumpApp(tester, api, token: testToken);

      expect(find.byKey(const Key('state-forbidden')), findsOneWidget);
      expect(find.byKey(const Key('state-empty')), findsNothing);
    });

    testWidgets('filter "Done" asks for completed and closed jobs', (
      tester,
    ) async {
      final api = signedInApi();
      await pumpApp(tester, api, token: testToken);

      await tester.tap(find.text('Done'));
      await tester.pumpAndSettle();
      final call = api.callsTo('GET /requests').last;
      expect(call.query['status'], ['COMPLETED', 'CLOSED']);
      expect(call.query['sort'], ['-updated_at']);
    });

    testWidgets('"Load more" fetches the next page', (tester) async {
      final api = signedInApi()
        ..on('GET /requests', (call) {
          final offset = call.query['offset']?.single ?? '0';
          return FakeReply(200, {
            'items': [
              jobSummary(id: 'job-$offset', title: 'Job at offset $offset'),
            ],
            'total': 2,
            'limit': 20,
            'offset': int.parse(offset),
          });
        });
      await pumpApp(tester, api, token: testToken);

      expect(find.text('Job at offset 0'), findsOneWidget);
      await tester.tap(find.byKey(const Key('load-more')));
      await tester.pumpAndSettle();
      expect(find.text('Job at offset 1'), findsOneWidget);
      expect(find.byKey(const Key('load-more')), findsNothing);
    });
  });

  group('job detail', () {
    testWidgets('shows MOB-02 fields in the org timezone', (tester) async {
      final api = signedInApi()
        ..reply('GET /requests/$jobId/estimates', 200, page([estimate()]));
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      expect(find.text('12 Chui Ave'), findsOneWidget);
      expect(find.text('HVAC'), findsOneWidget);
      expect(find.text('High priority'), findsOneWidget);
      // 04:00Z–06:00Z is 10:00–12:00 in Asia/Bishkek.
      expect(find.text('Mon 16 Nov, 10:00–12:00'), findsOneWidget);
      // Every section is its own card now: scroll to the lower ones.
      await scrollJobTo(tester, find.text('Access: Ask the guard for the key'));
      expect(find.text('Access: Ask the guard for the key'), findsOneWidget);
      await scrollJobTo(tester, find.text('AC-02 · Server room AC (AC)'));
      expect(find.text('AC-02 · Server room AC (AC)'), findsOneWidget);
      await scrollJobTo(tester, find.byKey(const Key('job-sla')));
      expect(find.textContaining('6 h of working time left'), findsOneWidget);
      await scrollJobTo(tester, find.byKey(const Key('job-estimate')));
      expect(find.text('v1 · Approved · 1 500.00 KGS'), findsOneWidget);
      await scrollJobTo(tester, find.textContaining('Dina Dispatcher'));
      expect(find.textContaining('Dina Dispatcher'), findsOneWidget);
    });

    testWidgets('buttons come only from allowed_actions', (tester) async {
      final api = signedInApi()
        ..reply(
          'GET /requests/$jobId',
          200,
          jobDetail(
            status: 'SCHEDULED',
            allowed: [transition('ACCEPTED'), transition('TRIAGED')],
          ),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      expect(find.byKey(const Key('action-ACCEPTED')), findsOneWidget);
      expect(find.byKey(const Key('action-TRIAGED')), findsOneWidget);
      expect(find.byKey(const Key('action-IN_PROGRESS')), findsNothing);
      expect(find.byKey(const Key('action-COMPLETED')), findsNothing);
      expect(find.byKey(const Key('action-add-note')), findsNothing);
      expect(find.byKey(const Key('action-use-material')), findsNothing);
      expect(find.byKey(const Key('action-add-photo')), findsNothing);
    });

    testWidgets('no allowed actions → explained, no buttons', (tester) async {
      final api = signedInApi()
        ..reply(
          'GET /requests/$jobId',
          200,
          jobDetail(status: 'CLOSED', allowed: []),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      expect(find.byKey(const Key('no-actions')), findsOneWidget);
    });

    testWidgets('a job of another org / no longer mine → "Not available"', (
      tester,
    ) async {
      final api = signedInApi()
        ..on(
          'GET /requests/$jobId',
          (_) => FakeReply.error(404, 'REQUEST_NOT_FOUND'),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      expect(find.byKey(const Key('state-not-found')), findsOneWidget);
    });
  });

  group('transitions', () {
    testWidgets('accept sends the status I saw and refreshes the job', (
      tester,
    ) async {
      var status = 'SCHEDULED';
      final api = signedInApi()
        ..on(
          'GET /requests/$jobId',
          (_) => FakeReply(
            200,
            jobDetail(
              status: status,
              allowed: status == 'SCHEDULED'
                  ? [transition('ACCEPTED'), transition('TRIAGED')]
                  : [transition('IN_PROGRESS'), transition('TRIAGED')],
            ),
          ),
        )
        ..on('POST /requests/$jobId/transitions', (call) {
          status = 'ACCEPTED';
          return FakeReply(200, jobDetail(status: status));
        });
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      await tester.tap(find.byKey(const Key('action-ACCEPTED')));
      await tester.pumpAndSettle();

      final sent = api.callsTo('POST /requests/$jobId/transitions').single;
      expect(sent.json, {
        'to_status': 'ACCEPTED',
        'expected_status': 'SCHEDULED',
      });
      expect(sent.header('X-Org-Id'), orgA);
      expect(find.text('Job accepted'), findsOneWidget);
      expect(find.byKey(const Key('action-IN_PROGRESS')), findsOneWidget);
    });

    testWidgets('block needs a reason: empty reason is not sent', (
      tester,
    ) async {
      final api = signedInApi()
        ..reply(
          'POST /requests/$jobId/transitions',
          200,
          jobDetail(status: 'BLOCKED'),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      await tester.tap(find.byKey(const Key('action-BLOCKED')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('dialog-confirm')));
      await tester.pumpAndSettle();
      expect(find.text('Required'), findsOneWidget);
      expect(api.callsTo('POST /requests/$jobId/transitions'), isEmpty);

      await tester.enterText(
        find.byKey(const Key('dialog-text')),
        'Waiting for a spare part',
      );
      await tester.tap(find.byKey(const Key('dialog-confirm')));
      await tester.pumpAndSettle();
      expect(
        api.callsTo('POST /requests/$jobId/transitions').single.json['reason'],
        'Waiting for a spare part',
      );
    });

    testWidgets('start refused with 409 ESTIMATE_NOT_APPROVED → clear '
        'message, no success', (tester) async {
      final api = signedInApi()
        ..reply(
          'GET /requests/$jobId',
          200,
          jobDetail(
            status: 'ACCEPTED',
            allowed: [transition('IN_PROGRESS'), transition('TRIAGED')],
          ),
        )
        ..on(
          'POST /requests/$jobId/transitions',
          (_) => FakeReply.error(
            409,
            'ESTIMATE_NOT_APPROVED',
            details: {
              'estimate_id': 'e2',
              'version': 2,
              'status': 'AWAITING_APPROVAL',
            },
          ),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);
      final loadsBefore = api.callsTo('GET /requests/$jobId').length;

      await tester.tap(find.byKey(const Key('action-IN_PROGRESS')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('failure-dialog')), findsOneWidget);
      expect(
        find.text(
          "You cannot start yet: Estimate v2 is waiting for the customer's "
          'approval.\n\nRequest ID: req-test',
        ),
        findsOneWidget,
      );
      expect(find.text('Work started'), findsNothing);
      expect(
        api.callsTo('GET /requests/$jobId').length,
        greaterThan(loadsBefore),
        reason: 'the job is refetched after a stale-state refusal',
      );
    });

    testWidgets('a pending estimate explains why "Start" is missing', (
      tester,
    ) async {
      final api = signedInApi()
        ..reply(
          'GET /requests/$jobId',
          200,
          jobDetail(status: 'ACCEPTED', allowed: [transition('TRIAGED')]),
        )
        ..reply(
          'GET /requests/$jobId/estimates',
          200,
          page([
            estimate(version: 2, status: 'AWAITING_APPROVAL'),
            estimate(version: 1, status: 'SUPERSEDED'),
          ]),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      expect(find.byKey(const Key('start-locked')), findsOneWidget);
      expect(
        find.text(
          "Start is locked: estimate v2 is waiting for the customer's "
          'approval.',
        ),
        findsOneWidget,
      );
      expect(find.byKey(const Key('action-IN_PROGRESS')), findsNothing);
    });

    testWidgets('decline goes back to the list', (tester) async {
      final api = signedInApi()
        ..reply(
          'GET /requests/$jobId',
          200,
          jobDetail(
            status: 'SCHEDULED',
            allowed: [transition('ACCEPTED'), transition('TRIAGED')],
          ),
        )
        ..reply(
          'POST /requests/$jobId/transitions',
          200,
          jobDetail(status: 'TRIAGED', allowed: []),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      await tester.tap(find.byKey(const Key('action-TRIAGED')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('dialog-confirm')));
      await tester.pumpAndSettle();

      final sent = api.callsTo('POST /requests/$jobId/transitions').single;
      expect(sent.json['to_status'], 'TRIAGED');
      expect(sent.json.containsKey('reason'), isFalse);
      expect(find.text('My jobs'), findsOneWidget);
      expect(find.text('Job declined'), findsOneWidget);
    });
  });

  group('complete', () {
    Future<void> openComplete(WidgetTester tester) async {
      await openJob(tester);
      await tester.tap(find.byKey(const Key('action-COMPLETED')));
      await tester.pumpAndSettle();
    }

    testWidgets('short note and missing photo are caught before sending', (
      tester,
    ) async {
      final api = signedInApi();
      await pumpApp(tester, api, token: testToken);
      await openComplete(tester);

      await tester.enterText(find.byKey(const Key('final-note')), 'Done.');
      await tester.tap(find.byKey(const Key('complete-submit')));
      await tester.pumpAndSettle();

      expect(find.textContaining('At least 20 characters'), findsOneWidget);
      expect(find.byKey(const Key('photo-error')), findsOneWidget);
      expect(api.callsTo('POST /requests/$jobId/transitions'), isEmpty);

      // A long enough note alone is still not enough.
      await tester.enterText(
        find.byKey(const Key('final-note')),
        'Replaced the drain pipe and cleaned the tray.',
      );
      await tester.tap(find.byKey(const Key('complete-submit')));
      await tester.pumpAndSettle();
      expect(find.textContaining('At least 20 characters'), findsNothing);
      expect(api.callsTo('POST /requests/$jobId/transitions'), isEmpty);
    });

    testWidgets('19 characters + spaces are not enough (trimmed)', (
      tester,
    ) async {
      final api = signedInApi()
        ..reply('GET /requests/$jobId', 200, jobDetail(hasPhoto: true));
      await pumpApp(tester, api, token: testToken);
      await openComplete(tester);

      await tester.enterText(
        find.byKey(const Key('final-note')),
        '   1234567890123456789   ',
      );
      await tester.tap(find.byKey(const Key('complete-submit')));
      await tester.pumpAndSettle();

      expect(find.textContaining('(now 19)'), findsOneWidget);
      expect(api.callsTo('POST /requests/$jobId/transitions'), isEmpty);
    });

    testWidgets('add a work photo, then complete', (tester) async {
      var hasPhoto = false;
      final api = signedInApi()
        ..on(
          'GET /requests/$jobId',
          (_) => FakeReply(200, jobDetail(hasPhoto: hasPhoto)),
        )
        ..on('POST /requests/$jobId/files', (call) {
          hasPhoto = true;
          return FakeReply(201, {
            'id': 'f1',
            'request_id': jobId,
            'kind': 'EVIDENCE',
            'note_id': null,
            'content_type': 'image/jpeg',
            'size_bytes': 4,
            'width': 1,
            'height': 1,
            'original_name': 'work.jpg',
            'uploaded_by_user_id': 'u-tech',
            'uploaded_by_name': 'Timur Technician',
            'created_at': '2026-11-14T05:00:00Z',
            'content_url': '/api/v1/files/f1/content',
          });
        })
        ..reply(
          'POST /requests/$jobId/transitions',
          200,
          jobDetail(status: 'COMPLETED', allowed: []),
        );
      final h = await pumpApp(tester, api, token: testToken);
      await openComplete(tester);

      await tester.tap(find.byKey(const Key('complete-add-photo')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('photo-gallery')));
      await tester.pumpAndSettle();

      expect(h.photos.picks, 1);
      final upload = api.callsTo('POST /requests/$jobId/files').single;
      expect(upload.formFields['kind'], 'EVIDENCE');
      expect(upload.formFields['client_command_id'], isNotEmpty);
      expect(find.text('Work photo of this visit: added'), findsOneWidget);

      await tester.enterText(
        find.byKey(const Key('final-note')),
        'Replaced the drain pipe and cleaned the tray.',
      );
      await tester.tap(find.byKey(const Key('complete-submit')));
      await tester.pumpAndSettle();

      final sent = api.callsTo('POST /requests/$jobId/transitions').single;
      expect(sent.json['to_status'], 'COMPLETED');
      expect(
        sent.json['note'],
        'Replaced the drain pipe and cleaned the tray.',
      );
      expect(find.text('Job completed'), findsOneWidget);
    });

    testWidgets('server refusal (422) is shown, never "completed"', (
      tester,
    ) async {
      final api = signedInApi()
        ..reply('GET /requests/$jobId', 200, jobDetail(hasPhoto: true))
        ..on(
          'POST /requests/$jobId/transitions',
          (_) => FakeReply.error(422, 'COMPLETION_PHOTO_REQUIRED'),
        );
      await pumpApp(tester, api, token: testToken);
      await openComplete(tester);

      await tester.enterText(
        find.byKey(const Key('final-note')),
        'Replaced the drain pipe and cleaned the tray.',
      );
      await tester.tap(find.byKey(const Key('complete-submit')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('complete-server-error')), findsOneWidget);
      expect(
        find.text('Add at least one photo of the work from this visit.'),
        findsOneWidget,
      );
      expect(find.text('Job completed'), findsNothing);
      expect(find.text('Complete job'), findsWidgets, reason: 'still here');
    });
  });

  group('notes, photos, materials', () {
    testWidgets('a note retried after a lost answer reuses its client id', (
      tester,
    ) async {
      var attempts = 0;
      final api = signedInApi()
        ..on('POST /requests/$jobId/notes', (call) {
          attempts++;
          if (attempts == 1) return FakeReply.error(503, 'DB_UNAVAILABLE');
          return FakeReply(201, {
            'id': 'note1',
            'request_id': jobId,
            'kind': 'NOTE',
            'visibility': call.json['visibility'],
            'body': call.json['body'],
            'author_user_id': 'u-tech',
            'author_name': 'Timur Technician',
            'created_at': '2026-11-14T05:00:00Z',
            'attachments': <Object?>[],
          });
        });
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);
      await tester.tap(find.byKey(const Key('action-add-note')));
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const Key('note-body')),
        'Customer asked to call before coming.',
      );
      await tester.tap(find.text('Internal'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('note-send')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('note-error')), findsOneWidget);
      expect(find.text('Note added'), findsNothing);

      await tester.tap(find.byKey(const Key('note-send')));
      await tester.pumpAndSettle();

      final sent = api.callsTo('POST /requests/$jobId/notes').toList();
      expect(sent, hasLength(2));
      expect(
        sent[1].json['client_command_id'],
        sent[0].json['client_command_id'],
      );
      expect(sent[1].json['visibility'], 'INTERNAL');
      expect(find.text('Note added'), findsOneWidget);
    });

    testWidgets('write-off with too little stock shows the numbers', (
      tester,
    ) async {
      final api = signedInApi()
        ..reply('GET /inventory/items', 200, page([stockItem(onHand: 3)]))
        ..on(
          'POST /requests/$jobId/materials',
          (_) => FakeReply.error(
            409,
            'INSUFFICIENT_STOCK',
            details: {'requested': 5, 'on_hand': 3},
          ),
        );
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);
      await tester.tap(find.byKey(const Key('action-use-material')));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('item-HV-FILTER')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('material-quantity')), '5');
      await tester.tap(find.byKey(const Key('material-confirm')));
      await tester.pumpAndSettle();

      final sent = api.callsTo('POST /requests/$jobId/materials').single;
      expect(sent.json['item_id'], itemId);
      expect(sent.json['quantity'], 5);
      expect(
        find.textContaining(
          'Not enough stock: you asked for 5, only 3 left. '
          'Nothing was written off.',
        ),
        findsOneWidget,
      );
      expect(find.textContaining('Written off'), findsNothing);
    });

    testWidgets('a successful write-off reports the remaining stock', (
      tester,
    ) async {
      final api = signedInApi()
        ..reply('GET /inventory/items', 200, page([stockItem()]))
        ..reply('POST /requests/$jobId/materials', 201, {
          'id': 'mu1',
          'request_id': jobId,
          'item_id': itemId,
          'item_code': 'HV-FILTER',
          'item_name': 'HVAC filter',
          'unit': 'pcs',
          'technician_id': 't1',
          'quantity': 2,
          'unit_price_tyiyn': 25000,
          'total_tyiyn': 50000,
          'unit_price_display': '250.00 KGS',
          'total_display': '500.00 KGS',
          'created_by_name': 'Timur Technician',
          'created_at': '2026-11-14T05:00:00Z',
          'on_hand_after': 1,
        });
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);
      await tester.tap(find.byKey(const Key('action-use-material')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('item-HV-FILTER')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('material-quantity')), '2');
      await tester.tap(find.byKey(const Key('material-confirm')));
      await tester.pumpAndSettle();

      expect(
        find.text('Written off: 2 pcs HV-FILTER. Left in stock: 1.'),
        findsOneWidget,
      );
    });

    testWidgets('quantity must be a whole number above 0', (tester) async {
      final api = signedInApi()
        ..reply('GET /inventory/items', 200, page([stockItem()]));
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);
      await tester.tap(find.byKey(const Key('action-use-material')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('item-HV-FILTER')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('material-quantity')), '0');
      await tester.tap(find.byKey(const Key('material-confirm')));
      await tester.pumpAndSettle();

      expect(find.text('Enter a whole number above 0'), findsOneWidget);
      expect(api.callsTo('POST /requests/$jobId/materials'), isEmpty);
    });
  });

  group('notifications and profile', () {
    testWidgets('unread badge, tap marks read and opens the job', (
      tester,
    ) async {
      var read = false;
      final api = signedInApi()
        ..on(
          'GET /notifications',
          (_) => FakeReply(200, {
            ...page([notification(read: read)]),
            'unread_count': read ? 0 : 1,
          }),
        )
        ..on('POST /notifications/n1/read', (_) {
          read = true;
          return FakeReply(200, notification(read: true));
        });
      await pumpApp(tester, api, token: testToken);

      expect(find.byKey(const Key('unread-badge')), findsOneWidget);
      await tester.tap(find.byKey(const Key('tab-notifications')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('notification-n1')));
      await tester.pumpAndSettle();

      expect(api.callsTo('POST /notifications/n1/read'), hasLength(1));
      expect(find.byKey(const Key('job-detail')), findsOneWidget);
    });

    testWidgets('profile shows my week: hours, time off, visits', (
      tester,
    ) async {
      final api = signedInApi();
      await pumpApp(tester, api, token: testToken);
      await tester.tap(find.byKey(const Key('tab-profile')));
      await tester.pumpAndSettle();

      expect(find.text('Timur Technician'), findsWidgets);
      await tester.scrollUntilVisible(find.byKey(const Key('my-week')), 200);
      expect(find.text('2026-11-16: 09:00–18:00'), findsOneWidget);
      expect(find.text('2026-11-17: Not available'), findsOneWidget);
      expect(find.text('  Time off: Training'), findsOneWidget);
      expect(
        find.text('  10:00–12:00 Server room AC drips water'),
        findsOneWidget,
      );
      expect(api.callsTo('GET /schedule').single.query['view'], ['week']);
    });
  });
}
