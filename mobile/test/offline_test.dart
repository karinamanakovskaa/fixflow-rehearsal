import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'support/fake_api.dart';
import 'support/fixtures.dart';
import 'support/harness.dart';

/// The fake API with the real API's idempotency for notes and work photos:
/// one stored record per client command id (API-03).
class IdempotentWrites {
  IdempotentWrites(FakeApi api) {
    api
      ..on('POST /requests/$jobId/notes', (call) {
        final id = call.json['client_command_id']! as String;
        notes[id] = call.json['body']! as String;
        return FakeReply(201, {
          'id': 'note-$id',
          'request_id': jobId,
          'kind': 'NOTE',
          'visibility': call.json['visibility'],
          'body': call.json['body'],
          'author_user_id': 'u-tech',
          'author_name': 'Timur Technician',
          'created_at': '2026-11-14T05:00:00Z',
          'attachments': <Object?>[],
        });
      })
      ..on('POST /requests/$jobId/files', (call) {
        final id = call.formFields['client_command_id']!;
        files.add(id);
        return FakeReply(201, {
          'id': 'file-$id',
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
          'content_url': '/api/v1/files/file-$id/content',
        });
      });
  }

  final notes = <String, String>{};
  final files = <String>{};
}

const noteText = 'Drain pipe replaced, tray cleaned.';

Future<void> writeNote(WidgetTester tester, String text) async {
  await tapVisible(tester, find.byKey(const Key('action-add-note')));
  await tester.enterText(find.byKey(const Key('note-body')), text);
  await tester.tap(find.byKey(const Key('note-send')));
  await tester.pumpAndSettle();
}

Future<void> addPhoto(WidgetTester tester) async {
  await tapVisible(tester, find.byKey(const Key('action-add-photo')));
  await tester.tap(find.byKey(const Key('photo-gallery')));
  await tester.pumpAndSettle();
}

String pendingCount(WidgetTester tester) =>
    tester.widget<Text>(find.byKey(const Key('pending-count')).first).data!;

void main() {
  testWidgets('MOB-04/08: offline after a restart shows the saved jobs with '
      '"updated at"; online-only actions are disabled with the reason', (
    tester,
  ) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);
    await openJob(tester); // the job detail is now on the phone

    await pumpApp(tester, api, restartOf: h, online: false);

    expect(find.byKey(const Key('offline-banner')), findsOneWidget);
    expect(find.byKey(const Key('cached-at')), findsOneWidget);
    expect(find.byKey(const Key('job-$jobId')), findsOneWidget);

    await openJob(tester);
    expect(find.byKey(const Key('cached-at')), findsOneWidget);
    final block = tester.widget<FilledButton>(
      find.byKey(const Key('action-BLOCKED')),
    );
    final material = tester.widget<OutlinedButton>(
      find.byKey(const Key('action-use-material')),
    );
    final note = tester.widget<OutlinedButton>(
      find.byKey(const Key('action-add-note')),
    );
    expect(block.onPressed, isNull);
    expect(material.onPressed, isNull);
    expect(note.onPressed, isNotNull, reason: 'notes work offline');
    expect(find.byKey(const Key('offline-actions-note')), findsOneWidget);
    // The saved job itself is readable offline (below the actions card).
    await scrollJobTo(tester, find.text('12 Chui Ave'));
    expect(find.text('12 Chui Ave'), findsOneWidget);
  });

  testWidgets('a job never opened is not invented offline', (tester) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);

    await pumpApp(tester, api, restartOf: h, online: false);
    await openJob(tester);

    expect(find.byKey(const Key('state-error')), findsOneWidget);
    expect(find.text('Could not load'), findsOneWidget);
  });

  testWidgets('E2E-04: offline note + photo survive a restart; back online '
      'the server gets exactly one note and one file', (tester) async {
    final api = signedInApi();
    final server = IdempotentWrites(api);
    final h = await pumpApp(tester, api, token: testToken);
    await openJob(tester);
    await h.goOffline(tester);

    await writeNote(tester, noteText);
    expect(find.textContaining('Saved on this phone'), findsOneWidget);
    await addPhoto(tester);
    expect(find.textContaining('Photo saved on this phone'), findsOneWidget);
    expect(api.callsTo('POST /requests/$jobId/notes'), isEmpty);
    expect(api.callsTo('POST /requests/$jobId/files'), isEmpty);
    expect(pendingCount(tester), '2');

    // The phone is restarted while still offline: the queue is still there.
    final h2 = await pumpApp(tester, api, restartOf: h, online: false);
    expect(pendingCount(tester), '2');
    await tester.tap(find.byKey(const Key('pending-sync')));
    await tester.pumpAndSettle();
    expect(find.text(noteText), findsOneWidget);
    expect(find.textContaining('Queued at'), findsNWidgets(2));
    expect(find.text('Waiting to be sent'), findsNWidgets(2));

    await h2.goOnline(tester);

    expect(api.callsTo('POST /requests/$jobId/notes'), hasLength(1));
    expect(api.callsTo('POST /requests/$jobId/files'), hasLength(1));
    expect(server.notes.values, [noteText]);
    expect(server.files, hasLength(1));
    expect(find.text('Nothing waiting'), findsOneWidget);
    expect(find.byKey(const Key('offline-banner')), findsNothing);
  });

  testWidgets('E2E-05: unassigned while offline → the note is not published, '
      'it stays as a conflict with the reason until the user deletes it', (
    tester,
  ) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);
    await openJob(tester);
    await h.goOffline(tester);
    await writeNote(tester, noteText);

    // Meanwhile the dispatcher takes the job away from this technician.
    api
      ..on(
        'POST /requests/$jobId/notes',
        (_) => FakeReply.error(404, 'REQUEST_NOT_FOUND'),
      )
      ..on(
        'GET /requests/$jobId',
        (_) => FakeReply.error(404, 'REQUEST_NOT_FOUND'),
      );
    await h.goOnline(tester);

    final sent = api.callsTo('POST /requests/$jobId/notes').toList();
    expect(sent, hasLength(1));
    final commandId = sent.single.json['client_command_id']! as String;

    await tester.tap(find.byKey(const Key('pending-sync')).first);
    await tester.pumpAndSettle();
    expect(find.text('Conflict: needs your decision'), findsOneWidget);
    expect(
      find.byKey(Key('outbox-reason-$commandId')),
      findsOneWidget,
      reason: 'the reason is shown',
    );
    expect(find.textContaining('no longer available to you'), findsOneWidget);
    expect(find.text(noteText), findsOneWidget, reason: 'draft kept');

    // Retry sends the very same command again; still refused, still kept.
    await tester.tap(find.byKey(Key('outbox-retry-$commandId')));
    await tester.pumpAndSettle();
    final again = api.callsTo('POST /requests/$jobId/notes').toList();
    expect(again, hasLength(2));
    expect(again.last.json['client_command_id'], commandId);
    expect(find.text(noteText), findsOneWidget);

    // Only an explicit, confirmed delete removes it.
    await tester.tap(find.byKey(Key('outbox-delete-$commandId')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Keep'));
    await tester.pumpAndSettle();
    expect(find.text(noteText), findsOneWidget);

    await tester.tap(find.byKey(Key('outbox-delete-$commandId')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('confirm-delete-draft')));
    await tester.pumpAndSettle();
    expect(find.text('Nothing waiting'), findsOneWidget);
  });

  testWidgets('edit a conflicting note: new client id, then it is sent', (
    tester,
  ) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);
    await openJob(tester);
    await h.goOffline(tester);
    await writeNote(tester, noteText);
    api.on(
      'POST /requests/$jobId/notes',
      (_) => FakeReply.error(409, 'REQUEST_FINAL'),
    );
    await h.goOnline(tester);
    final firstId = api
        .callsTo('POST /requests/$jobId/notes')
        .single
        .json['client_command_id'];

    await tester.tap(find.byKey(const Key('pending-sync')).first);
    await tester.pumpAndSettle();
    expect(find.textContaining('closed or canceled'), findsOneWidget);

    final server = IdempotentWrites(api);
    await tester.tap(find.byKey(Key('outbox-edit-$firstId')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('edit-note-body')),
      'Corrected note text.',
    );
    await tester.tap(find.byKey(const Key('edit-note-save')));
    await tester.pumpAndSettle();

    final calls = api.callsTo('POST /requests/$jobId/notes').toList();
    expect(calls, hasLength(2));
    expect(calls.last.json['client_command_id'], isNot(firstId));
    expect(server.notes.values, ['Corrected note text.']);
    expect(find.text('Nothing waiting'), findsOneWidget);
  });

  testWidgets('sign-out warns about unsent entries and keeps them', (
    tester,
  ) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);
    await openJob(tester);
    await h.goOffline(tester);
    await writeNote(tester, noteText);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('tab-profile')));
    await tester.pumpAndSettle();
    await tapVisible(tester, find.byKey(const Key('logout')));
    expect(find.byKey(const Key('logout-unsent')), findsOneWidget);
    await tester.tap(find.byKey(const Key('confirm-logout')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('login-submit')), findsOneWidget);

    final rows = await h.db.query('outbox');
    expect(rows, hasLength(1), reason: 'the draft stays on the phone');
    expect(await h.db.query('cache_entries'), isEmpty);
  });
}
