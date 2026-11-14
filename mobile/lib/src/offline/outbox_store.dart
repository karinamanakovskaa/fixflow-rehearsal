import 'dart:io';
import 'dart:typed_data';

import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';

enum OutboxKind { note, photo }

/// PENDING: waits to be sent · SENDING: being sent right now ·
/// FAILED: the server had a problem (5xx), sent again on the next sync ·
/// CONFLICT: the server refused it (403/404/409/422); waits for the user.
enum OutboxStatus { pending, sending, failed, conflict }

/// A note or work photo that the server has not confirmed yet.
class OutboxItem {
  const OutboxItem({
    required this.seq,
    required this.id,
    required this.owner,
    required this.jobId,
    required this.jobTitle,
    required this.kind,
    required this.status,
    required this.attempts,
    required this.createdAt,
    required this.updatedAt,
    this.body,
    this.visibility,
    this.filePath,
    this.fileName,
    this.errorCode,
    this.errorMessage,
  });

  factory OutboxItem.fromRow(Map<String, Object?> row) => OutboxItem(
    seq: row['seq']! as int,
    id: row['id']! as String,
    owner: row['owner']! as String,
    jobId: row['job_id']! as String,
    jobTitle: row['job_title']! as String,
    kind: row['kind'] == 'PHOTO' ? OutboxKind.photo : OutboxKind.note,
    body: row['body'] as String?,
    visibility: row['visibility'] as String?,
    filePath: row['file_path'] as String?,
    fileName: row['file_name'] as String?,
    status: OutboxStatus.values.byName(
      (row['status']! as String).toLowerCase(),
    ),
    attempts: row['attempts']! as int,
    errorCode: row['error_code'] as String?,
    errorMessage: row['error_message'] as String?,
    createdAt: DateTime.parse(row['created_at']! as String).toUtc(),
    updatedAt: DateTime.parse(row['updated_at']! as String).toUtc(),
  );

  /// Order of creation; the sync sends items of one job in this order.
  final int seq;

  /// The client command id: the server stores this command only once.
  final String id;
  final String owner;
  final String jobId;
  final String jobTitle;
  final OutboxKind kind;
  final String? body;
  final String? visibility;
  final String? filePath;
  final String? fileName;
  final OutboxStatus status;
  final int attempts;
  final String? errorCode;
  final String? errorMessage;

  /// When the technician created it (shown as "queued at").
  final DateTime createdAt;
  final DateTime updatedAt;
}

String _statusName(OutboxStatus s) => s.name.toUpperCase();

/// The outbox table plus the photo files next to it. Survives app restarts:
/// everything is written to disk before the app tries to send it.
///
/// File operations are synchronous on purpose: they are small, and the
/// order "file on disk, then row in the table" must be strict.
class OutboxStore {
  OutboxStore(this._db, this.photoDir, {DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  final Database _db;
  final String photoDir;
  final DateTime Function() _clock;

  String _now() => _clock().toUtc().toIso8601String();

  Future<OutboxItem> enqueueNote({
    required String id,
    required String owner,
    required String jobId,
    required String jobTitle,
    required String body,
    required String visibility,
  }) => _insert({
    'id': id,
    'owner': owner,
    'job_id': jobId,
    'job_title': jobTitle,
    'kind': 'NOTE',
    'body': body,
    'visibility': visibility,
  });

  Future<OutboxItem> enqueuePhoto({
    required String id,
    required String owner,
    required String jobId,
    required String jobTitle,
    required Uint8List bytes,
    required String fileName,
  }) async {
    Directory(photoDir).createSync(recursive: true);
    final ext = p.extension(fileName).toLowerCase();
    final path = p.join(photoDir, '$id${ext.length <= 5 ? ext : ''}');
    File(path).writeAsBytesSync(bytes, flush: true);
    try {
      return await _insert({
        'id': id,
        'owner': owner,
        'job_id': jobId,
        'job_title': jobTitle,
        'kind': 'PHOTO',
        'file_path': path,
        'file_name': fileName,
      });
    } on Object {
      _deleteFile(path); // No orphan file without a queue entry.
      rethrow;
    }
  }

  Future<OutboxItem> _insert(Map<String, Object?> values) async {
    final now = _now();
    await _db.insert('outbox', {
      ...values,
      'status': 'PENDING',
      'attempts': 0,
      'created_at': now,
      'updated_at': now,
    });
    return (await get(values['id']! as String))!;
  }

  Future<OutboxItem?> get(String id) async {
    final rows = await _db.query('outbox', where: 'id = ?', whereArgs: [id]);
    return rows.isEmpty ? null : OutboxItem.fromRow(rows.single);
  }

  /// Everything of one user in one organization, oldest first.
  Future<List<OutboxItem>> list(String owner) async {
    final rows = await _db.query(
      'outbox',
      where: 'owner = ?',
      whereArgs: [owner],
      orderBy: 'seq',
    );
    return rows.map(OutboxItem.fromRow).toList();
  }

  Future<int> countForUser(String userId) async {
    final rows = await _db.rawQuery(
      'SELECT COUNT(*) AS n FROM outbox WHERE owner LIKE ?',
      ['$userId:%'],
    );
    return rows.single['n']! as int;
  }

  Future<void> markSending(String id) => _db.rawUpdate(
    'UPDATE outbox SET status = ?, attempts = attempts + 1, updated_at = ? '
    'WHERE id = ?',
    ['SENDING', _now(), id],
  );

  Future<void> markPending(String id) => _setStatus(id, OutboxStatus.pending);

  Future<void> markFailed(String id, String? code, String message) =>
      _setStatus(id, OutboxStatus.failed, code: code, message: message);

  Future<void> markConflict(String id, String? code, String message) =>
      _setStatus(id, OutboxStatus.conflict, code: code, message: message);

  /// "Retry": the very same command (same id) goes back into the queue.
  Future<void> requeue(String id) => _setStatus(id, OutboxStatus.pending);

  Future<void> _setStatus(
    String id,
    OutboxStatus status, {
    String? code,
    String? message,
  }) => _db.update(
    'outbox',
    {
      'status': _statusName(status),
      'error_code': code,
      'error_message': message,
      'updated_at': _now(),
    },
    where: 'id = ?',
    whereArgs: [id],
  );

  /// "Edit": changed content is a NEW command, so it gets a new client
  /// command id (the old id with other content would be refused with 409
  /// IDEMPOTENCY_KEY_REUSED). It keeps its place in the queue.
  Future<OutboxItem> editNote(
    String id, {
    required String newId,
    required String body,
    required String visibility,
  }) async {
    await _db.update(
      'outbox',
      {
        'id': newId,
        'body': body,
        'visibility': visibility,
        'status': 'PENDING',
        'attempts': 0,
        'error_code': null,
        'error_message': null,
        'updated_at': _now(),
      },
      where: 'id = ? AND kind = ?',
      whereArgs: [id, 'NOTE'],
    );
    return (await get(newId))!;
  }

  /// Deletes the entry and its photo file. Used after the server confirmed
  /// it, or when the user explicitly deleted a draft.
  Future<void> remove(String id) async {
    final item = await get(id);
    if (item == null) return;
    await _db.delete('outbox', where: 'id = ?', whereArgs: [id]);
    if (item.filePath != null) _deleteFile(item.filePath!);
  }

  Uint8List photoBytes(OutboxItem item) =>
      File(item.filePath!).readAsBytesSync();

  static void _deleteFile(String path) {
    final file = File(path);
    if (file.existsSync()) file.deleteSync();
  }
}
