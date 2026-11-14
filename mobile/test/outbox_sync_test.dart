import 'dart:io';
import 'dart:typed_data';

import 'package:fixflow_technician/src/core/api_error.dart';
import 'package:fixflow_technician/src/offline/jobs_cache.dart';
import 'package:fixflow_technician/src/offline/local_db.dart';
import 'package:fixflow_technician/src/offline/outbox_store.dart';
import 'package:fixflow_technician/src/offline/sync_engine.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'support/fake_jobs_server.dart';
import 'support/harness.dart';

/// QA-03 / MOB-04..07: the outbox on a real SQLite file (sqflite_common_ffi)
/// and the sync engine against a server with API-style idempotency.
void main() {
  const owner = 'u-tech:org-a';
  const job1 = 'job-1';
  const job2 = 'job-2';
  final photoBytes = Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xD9]);

  late String dir;
  late String dbPath;

  setUp(() {
    dir = testTempDir('sync');
    dbPath = p.join(dir, 'fixflow.db');
  });

  /// Opens the database like a fresh app process does.
  Future<(Database, OutboxStore)> start() async {
    final db = await openLocalDatabase(databaseFactoryFfiNoIsolate, dbPath);
    addTearDown(db.close);
    return (db, OutboxStore(db, p.join(dir, 'photos')));
  }

  Future<OutboxItem> note(OutboxStore s, String id, String job, String body) =>
      s.enqueueNote(
        id: id,
        owner: owner,
        jobId: job,
        jobTitle: 'Job $job',
        body: body,
        visibility: 'PUBLIC',
      );

  group('outbox survives an app restart', () {
    test('entries, order, content and the photo file are kept', () async {
      var (db, store) = await start();
      await note(store, 'c-1', job1, 'Arrived, the unit is off.');
      final photo = await store.enqueuePhoto(
        id: 'c-2',
        owner: owner,
        jobId: job1,
        jobTitle: 'Job $job1',
        bytes: photoBytes,
        fileName: 'leak.jpg',
      );
      await note(store, 'c-3', job2, 'Waiting for the guard.');
      await db.close();

      (db, store) = await start();
      final items = await store.list(owner);
      expect(items.map((i) => i.id), ['c-1', 'c-2', 'c-3']);
      expect(items.first.body, 'Arrived, the unit is off.');
      expect(items.first.status, OutboxStatus.pending);
      expect(items[1].kind, OutboxKind.photo);
      expect(File(photo.filePath!).existsSync(), isTrue);
      expect(store.photoBytes(items[1]), photoBytes);
      // Another account / organization on the same phone sees nothing.
      expect(await store.list('u-other:org-a'), isEmpty);
    });

    test('an entry interrupted while sending is pending again', () async {
      var (db, store) = await start();
      await note(store, 'c-1', job1, 'Half sent when the app was killed.');
      await store.markSending('c-1');
      await db.close();

      (db, store) = await start();
      final item = (await store.list(owner)).single;
      expect(item.status, OutboxStatus.pending);
      expect(item.attempts, 1);
    });

    test('sign-out clears cached jobs but keeps the outbox', () async {
      final (db, store) = await start();
      final cache = JobsCache(db, owner);
      await cache.put('job:$job1', {'x': 1}, DateTime.utc(2026, 11, 14));
      await note(store, 'c-1', job1, 'Not sent yet.');

      await JobsCache.clearUser(db, 'u-tech');

      expect(await cache.get('job:$job1'), isNull);
      expect(await store.list(owner), hasLength(1));
    });
  });

  group('replay is idempotent (MOB-06)', () {
    test('a lost answer is replayed with the same id: one note', () async {
      final (_, store) = await start();
      final server = FakeJobsServer()..loseNextAnswer = true;
      final engine = SyncEngine(store, server);
      await note(store, 'c-1', job1, 'Replaced the filter.');

      final first = await engine.run(owner);
      expect(first.stoppedOffline, isTrue);
      expect((await store.list(owner)).single.status, OutboxStatus.pending);

      final second = await engine.run(owner);
      expect(second.sent.map((i) => i.id), ['c-1']);
      expect(server.attempts.map((a) => a.$3), ['c-1', 'c-1']);
      expect(server.notes.keys, ['c-1'], reason: 'exactly one note');
      expect(await store.list(owner), isEmpty);
    });

    test('killed mid-send, restarted: same id again, one photo', () async {
      var (db, store) = await start();
      final server = FakeJobsServer();
      await store.enqueuePhoto(
        id: 'c-9',
        owner: owner,
        jobId: job1,
        jobTitle: 'Job $job1',
        bytes: photoBytes,
        fileName: 'done.jpg',
      );
      // The server stored it, then the process died before the answer.
      server.loseNextAnswer = true;
      await SyncEngine(store, server).run(owner);
      await db.close();

      (db, store) = await start();
      final report = await SyncEngine(store, server).run(owner);
      expect(report.sent.single.id, 'c-9');
      expect(server.photos.keys, ['c-9']);
      expect(server.photos['c-9']!.bytes, photoBytes);
      expect(Directory(p.join(dir, 'photos')).listSync(), isEmpty);
    });

    test('entries of one job are sent in the order they were made', () async {
      final (_, store) = await start();
      final server = FakeJobsServer();
      await note(store, 'c-1', job1, 'First');
      await note(store, 'c-2', job2, 'Other job');
      await note(store, 'c-3', job1, 'Second');

      await SyncEngine(store, server).run(owner);

      expect(server.attempts.map((a) => a.$3), ['c-1', 'c-2', 'c-3']);
    });
  });

  group('conflicts keep the draft (MOB-07)', () {
    test('unassigned while offline: conflict with a reason, draft kept, '
        'later entries of that job wait, other jobs go on', () async {
      final (_, store) = await start();
      final server = FakeJobsServer()..unassigned.add(job1);
      await note(store, 'c-1', job1, 'Fixed the drain pipe.');
      await note(store, 'c-2', job1, 'Customer signed off.');
      await note(store, 'c-3', job2, 'Unrelated job.');

      final report = await SyncEngine(store, server).run(owner);

      expect(report.conflicts.map((i) => i.id), ['c-1']);
      expect(report.sent.map((i) => i.id), ['c-3']);
      expect(server.notes.keys, ['c-3'], reason: 'nothing published silently');
      final items = await store.list(owner);
      expect(items.map((i) => i.id), ['c-1', 'c-2']);
      expect(items[0].status, OutboxStatus.conflict);
      expect(items[0].body, 'Fixed the drain pipe.');
      expect(items[0].errorCode, 'REQUEST_NOT_FOUND');
      expect(items[0].errorMessage, contains('no longer available to you'));
      expect(items[1].status, OutboxStatus.pending, reason: 'waits in order');

      // A new sync does not touch the conflict by itself.
      await SyncEngine(store, server).run(owner);
      expect(server.attempts.where((a) => a.$3 == 'c-1'), hasLength(1));
      expect((await store.list(owner)).first.status, OutboxStatus.conflict);
    });

    test('retry re-sends the same id; edit sends a new id; delete only on '
        'request', () async {
      final (_, store) = await start();
      final server = FakeJobsServer()
        ..failures[job1] = [
          const ApiFailure(
            kind: FailureKind.forbidden,
            statusCode: 403,
            code: 'NOT_ASSIGNED_TECHNICIAN',
          ),
        ];
      await note(store, 'c-1', job1, 'Draft');
      final engine = SyncEngine(store, server);

      await engine.run(owner);
      final conflict = (await store.list(owner)).single;
      expect(conflict.errorMessage, contains('no longer assigned'));

      await store.requeue('c-1');
      await engine.run(owner);
      expect(server.attempts.map((a) => a.$3), ['c-1', 'c-1']);
      expect(server.notes.keys, ['c-1']);

      await note(store, 'c-2', job1, 'Second draft');
      server.unassigned.add(job1);
      await engine.run(owner);
      final before = (await store.get('c-2'))!;
      expect(before.status, OutboxStatus.conflict);
      final edited = await store.editNote(
        'c-2',
        newId: 'c-2b',
        body: 'Second draft, corrected',
        visibility: 'INTERNAL',
      );
      expect(edited.status, OutboxStatus.pending);
      expect(edited.seq, before.seq, reason: 'keeps its place in the queue');
      expect(await store.get('c-2'), isNull, reason: 'old id is gone');
      server.unassigned.clear();
      await engine.run(owner);
      expect(server.notes.keys, ['c-1', 'c-2b']);
      expect(server.notes['c-2b']!.visibility, 'INTERNAL');

      await note(store, 'c-3', job1, 'Will be deleted');
      server.unassigned.add(job1);
      await engine.run(owner);
      expect(await store.list(owner), hasLength(1), reason: 'still kept');
      await store.remove('c-3');
      expect(await store.list(owner), isEmpty);
    });

    test(
      'server error (5xx) is kept as failed and sent on the next sync',
      () async {
        final (_, store) = await start();
        final server = FakeJobsServer()
          ..failures[job1] = [
            const ApiFailure(kind: FailureKind.server, statusCode: 503),
          ];
        await note(store, 'c-1', job1, 'Sent later');
        final engine = SyncEngine(store, server);

        final first = await engine.run(owner);
        expect(first.failed.single.id, 'c-1');
        expect((await store.list(owner)).single.status, OutboxStatus.failed);

        await engine.run(owner);
        expect(server.notes.keys, ['c-1']);
        expect(await store.list(owner), isEmpty);
      },
    );

    test('401 stops the sync and keeps everything pending', () async {
      final (_, store) = await start();
      final server = FakeJobsServer()
        ..failures[job1] = [
          const ApiFailure(kind: FailureKind.unauthorized, statusCode: 401),
        ];
      await note(store, 'c-1', job1, 'After sign-in');
      await note(store, 'c-2', job2, 'Also after sign-in');

      final report = await SyncEngine(store, server).run(owner);

      expect(report.stoppedUnauthorized, isTrue);
      expect(server.attempts, hasLength(1));
      final items = await store.list(owner);
      expect(items.map((i) => i.status), everyElement(OutboxStatus.pending));
    });

    test('a photo whose file disappeared becomes a conflict', () async {
      final (_, store) = await start();
      final item = await store.enqueuePhoto(
        id: 'c-1',
        owner: owner,
        jobId: job1,
        jobTitle: 'Job $job1',
        bytes: photoBytes,
        fileName: 'x.jpg',
      );
      File(item.filePath!).deleteSync();

      await SyncEngine(store, FakeJobsServer()).run(owner);

      final kept = (await store.list(owner)).single;
      expect(kept.status, OutboxStatus.conflict);
      expect(kept.errorMessage, contains('missing'));
    });
  });
}
