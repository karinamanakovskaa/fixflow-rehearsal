import 'dart:typed_data';

import 'package:fixflow_technician/src/core/api_error.dart';
import 'package:fixflow_technician/src/core/json.dart';
import 'package:fixflow_technician/src/jobs/job_models.dart';
import 'package:fixflow_technician/src/jobs/jobs_repository.dart';

/// A server for sync tests that behaves like the real API's idempotency
/// (API-03): a known client command id with the same content returns the
/// stored note/file instead of creating another one.
class FakeJobsServer implements JobsRepository {
  /// Stored notes and photos by client command id (what "the server has").
  final notes = <String, NoteCommand>{};
  final photos = <String, PhotoCommand>{};

  /// Every delivery attempt, in order: (kind, job id, client command id).
  final attempts = <(String, String, String)>[];

  /// Next answers to fake, per job id. Empty → normal success.
  final failures = <String, List<ApiFailure>>{};

  /// Store the command, then "lose" the answer (network drop after commit).
  bool loseNextAnswer = false;

  /// Jobs the technician no longer has access to (→ 404 on every write).
  final unassigned = <String>{};

  static const notFound = ApiFailure(
    kind: FailureKind.notFound,
    statusCode: 404,
    code: 'REQUEST_NOT_FOUND',
  );

  void _check(String jobId) {
    if (unassigned.contains(jobId)) throw notFound;
    final queue = failures[jobId];
    if (queue != null && queue.isNotEmpty) throw queue.removeAt(0);
  }

  void _maybeLose() {
    if (loseNextAnswer) {
      loseNextAnswer = false;
      throw const ApiFailure(kind: FailureKind.network);
    }
  }

  @override
  Future<Note> addNote(String id, NoteCommand command) async {
    attempts.add(('NOTE', id, command.clientCommandId));
    _check(id);
    final known = notes[command.clientCommandId];
    if (known != null && known.body != command.body) {
      throw const ApiFailure(
        kind: FailureKind.conflict,
        statusCode: 409,
        code: 'IDEMPOTENCY_KEY_REUSED',
      );
    }
    notes[command.clientCommandId] = command;
    _maybeLose();
    return Note(
      id: 'n-${command.clientCommandId}',
      body: command.body,
      visibility: command.visibility,
      authorName: 'Timur Technician',
      createdAt: DateTime.utc(2026, 11, 14, 5),
    );
  }

  @override
  Future<FileInfo> uploadWorkPhoto(String id, PhotoCommand command) async {
    attempts.add(('PHOTO', id, command.clientCommandId));
    _check(id);
    photos[command.clientCommandId] = command;
    _maybeLose();
    return FileInfo(
      id: 'f-${command.clientCommandId}',
      kind: 'EVIDENCE',
      contentUrl: '/api/v1/files/x/content',
      uploadedByName: 'Timur Technician',
      createdAt: DateTime.utc(2026, 11, 14, 5),
    );
  }

  @override
  Future<Paged<JobSummary>> listJobs(
    JobFilter filter, {
    int offset = 0,
    int limit = 20,
  }) => throw UnimplementedError();

  @override
  Future<JobBundle> loadJob(String id) => throw UnimplementedError();

  @override
  Future<JobDetail> transition(String id, TransitionCommand command) =>
      throw UnimplementedError();

  @override
  Future<MaterialUsage> useMaterial(String id, MaterialCommand command) =>
      throw UnimplementedError();

  @override
  Future<List<StockItem>> listStockItems({String query = ''}) =>
      throw UnimplementedError();

  @override
  Future<Uint8List> fileContent(FileInfo file) => throw UnimplementedError();
}
