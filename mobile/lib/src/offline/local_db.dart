import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:sqflite/sqflite.dart';

import '../core/api_client.dart';

/// The phone's own SQLite database (MOB-04): the last synced jobs and the
/// outbox of notes/photos that were not confirmed by the server yet.
///
/// The server stays the source of truth: the cache is only for reading
/// without a network, and every queued command is checked by the server
/// when it is finally sent.
const localDbVersion = 1;

Future<Database> openLocalDatabase(DatabaseFactory factory, String path) =>
    factory.openDatabase(
      path,
      options: OpenDatabaseOptions(
        version: localDbVersion,
        // Tests open several in-memory databases side by side.
        singleInstance: false,
        onCreate: (db, version) async {
          final batch = db.batch()
            ..execute('''
              CREATE TABLE cache_entries (
                owner TEXT NOT NULL,
                cache_key TEXT NOT NULL,
                json TEXT NOT NULL,
                synced_at TEXT NOT NULL,
                PRIMARY KEY (owner, cache_key)
              )''')
            // seq keeps the order in which the technician created things;
            // id is the client command id sent to the server.
            ..execute('''
              CREATE TABLE outbox (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                id TEXT NOT NULL UNIQUE,
                owner TEXT NOT NULL,
                job_id TEXT NOT NULL,
                job_title TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('NOTE', 'PHOTO')),
                body TEXT,
                visibility TEXT,
                file_path TEXT,
                file_name TEXT,
                status TEXT NOT NULL
                  CHECK (status IN ('PENDING', 'SENDING', 'FAILED', 'CONFLICT')),
                attempts INTEGER NOT NULL DEFAULT 0,
                error_code TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
              )''')
            ..execute('CREATE INDEX outbox_owner_seq ON outbox (owner, seq)');
          await batch.commit(noResult: true);
        },
        // Opening = a new app process: nothing can be in flight. An entry
        // left in SENDING (app killed mid-send) is sent again with the same
        // client command id; the server answers with the original result.
        onOpen: (db) => db.update(
          'outbox',
          {'status': 'PENDING'},
          where: 'status = ?',
          whereArgs: ['SENDING'],
        ),
      ),
    );

/// Opened in `main()` (and in tests) and passed in with `overrideWithValue`.
final localDatabaseProvider = Provider<Database>(
  (ref) => throw UnimplementedError('localDatabaseProvider not overridden'),
);

/// Folder for photos waiting in the outbox (set in `main()` and in tests).
/// Photos are files, not BLOBs: Android cannot read large BLOBs reliably.
final outboxPhotoDirProvider = Provider<String>(
  (ref) => throw UnimplementedError('outboxPhotoDirProvider not overridden'),
);

/// Cache and outbox belong to one user in one organization: another
/// account or organization on the same phone never sees them.
String ownerKey(String userId, String orgId) => '$userId:$orgId';

final offlineOwnerProvider = Provider<String?>((ref) {
  final session = ref.watch(apiSessionProvider);
  if (session == null) return null;
  return ownerKey(session.me.userId, session.org.organizationId);
});
