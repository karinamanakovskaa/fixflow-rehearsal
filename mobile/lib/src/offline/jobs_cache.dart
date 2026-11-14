import 'dart:convert';

import 'package:sqflite/sqflite.dart';

import '../core/json.dart';

/// One cached server answer and when it was received.
class CachedJson {
  const CachedJson(this.json, this.syncedAt);

  final Json json;
  final DateTime syncedAt;
}

/// The last server answers for job lists and job details (MOB-04), stored
/// as the raw JSON the server sent, so the same parsers read them.
class JobsCache {
  JobsCache(this._db, this.owner);

  final Database _db;
  final String owner;

  /// Details of jobs not opened for this long are dropped.
  static const keepFor = Duration(days: 14);

  static String listKey(String filter) => 'list:$filter';
  static String jobKey(String id) => 'job:$id';

  Future<void> put(String key, Json json, DateTime syncedAt) async {
    await _db.insert('cache_entries', {
      'owner': owner,
      'cache_key': key,
      'json': jsonEncode(json),
      'synced_at': syncedAt.toUtc().toIso8601String(),
    }, conflictAlgorithm: ConflictAlgorithm.replace);
    final cutoff = syncedAt.toUtc().subtract(keepFor).toIso8601String();
    await _db.delete(
      'cache_entries',
      where: 'owner = ? AND synced_at < ?',
      whereArgs: [owner, cutoff],
    );
  }

  Future<CachedJson?> get(String key) async {
    final rows = await _db.query(
      'cache_entries',
      where: 'owner = ? AND cache_key = ?',
      whereArgs: [owner, key],
    );
    if (rows.isEmpty) return null;
    final row = rows.single;
    try {
      return CachedJson(
        asJson(jsonDecode(row['json']! as String)),
        DateTime.parse(row['synced_at']! as String).toUtc(),
      );
    } on FormatException {
      return null; // A broken entry is treated as "not cached".
    }
  }

  Future<void> remove(String key) => _db.delete(
    'cache_entries',
    where: 'owner = ? AND cache_key = ?',
    whereArgs: [owner, key],
  );

  /// Sign-out: the cached jobs (customer names, addresses) of this user in
  /// every organization are deleted. The outbox is NOT touched (MOB-07).
  static Future<void> clearUser(Database db, String userId) => db.delete(
    'cache_entries',
    where: 'owner LIKE ?',
    whereArgs: ['$userId:%'],
  );
}
