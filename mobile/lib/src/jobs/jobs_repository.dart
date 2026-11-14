import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../core/json.dart';
import '../offline/cached_jobs_repository.dart';
import '../offline/jobs_cache.dart';
import '../offline/local_db.dart';
import '../offline/network_status.dart';
import 'job_models.dart';

enum JobFilter { active, done, all }

/// Everything the job screens need. Screens depend only on this interface:
/// phase 12 wraps [RemoteJobsRepository] with a SQLite cache and an outbox
/// (offline notes/photos) without changing the screens.
///
/// Every method throws `ApiFailure` on error and never reports success for
/// a failed call.
abstract interface class JobsRepository {
  Future<Paged<JobSummary>> listJobs(
    JobFilter filter, {
    int offset = 0,
    int limit = 20,
  });

  Future<JobBundle> loadJob(String id);

  Future<JobDetail> transition(String id, TransitionCommand command);

  Future<Note> addNote(String id, NoteCommand command);

  Future<FileInfo> uploadWorkPhoto(String id, PhotoCommand command);

  Future<MaterialUsage> useMaterial(String id, MaterialCommand command);

  Future<List<StockItem>> listStockItems({String query = ''});

  Future<Uint8List> fileContent(FileInfo file);
}

class RemoteJobsRepository implements JobsRepository {
  RemoteJobsRepository(this._api);

  final OrgApi _api;

  @override
  Future<Paged<JobSummary>> listJobs(
    JobFilter filter, {
    int offset = 0,
    int limit = 20,
  }) async => Paged.fromJson(
    await listJobsJson(filter, offset: offset, limit: limit),
    JobSummary.fromJson,
  );

  /// The raw server page (the offline cache stores exactly this).
  Future<Json> listJobsJson(
    JobFilter filter, {
    int offset = 0,
    int limit = 20,
  }) async {
    final json = await _api.getJson(
      '/requests',
      query: {
        'status': switch (filter) {
          JobFilter.active => activeStatuses,
          JobFilter.done => doneStatuses,
          JobFilter.all => null,
        },
        // Open work: the most urgent deadline first; history: newest first.
        'sort': filter == JobFilter.active ? 'sla_due_at' : '-updated_at',
        'limit': limit,
        'offset': offset,
      }..removeWhere((_, v) => v == null),
    );
    // Parsed once here, so a broken answer never reaches the cache.
    Paged.fromJson(json, JobSummary.fromJson);
    return json;
  }

  @override
  Future<JobBundle> loadJob(String id) async =>
      JobBundle.fromJson(await loadJobJson(id));

  /// `{detail, estimates, notes, materials}` as the server sent them.
  Future<Json> loadJobJson(String id) async {
    // The detail first: a 403/404 there ends the load with the right state.
    final detail = await _api.getJson('/requests/$id');
    final results = await Future.wait([
      _api.getJson('/requests/$id/estimates', query: {'limit': 100}),
      _api.getJson('/requests/$id/notes', query: {'limit': 100}),
      _api.getJson('/requests/$id/materials', query: {'limit': 100}),
    ]);
    final json = {
      'detail': detail,
      'estimates': results[0],
      'notes': results[1],
      'materials': results[2],
    };
    try {
      JobBundle.fromJson(json);
    } on FormatException catch (e) {
      throw ApiFailure(
        kind: FailureKind.unexpected,
        serverMessage: 'Unexpected answer from the server (${e.message})',
      );
    }
    return json;
  }

  @override
  Future<JobDetail> transition(String id, TransitionCommand command) async =>
      JobDetail.fromJson(
        await _api.postJson(
          '/requests/$id/transitions',
          body: command.toJson(),
        ),
      );

  @override
  Future<Note> addNote(String id, NoteCommand command) async => Note.fromJson(
    await _api.postJson('/requests/$id/notes', body: command.toJson()),
  );

  @override
  Future<FileInfo> uploadWorkPhoto(String id, PhotoCommand command) async {
    final form = FormData.fromMap({
      'kind': 'EVIDENCE',
      'client_command_id': command.clientCommandId,
      'file': MultipartFile.fromBytes(
        command.bytes,
        filename: command.fileName,
      ),
    });
    return FileInfo.fromJson(await _api.postForm('/requests/$id/files', form));
  }

  @override
  Future<MaterialUsage> useMaterial(String id, MaterialCommand command) async =>
      MaterialUsage.fromJson(
        await _api.postJson('/requests/$id/materials', body: command.toJson()),
      );

  @override
  Future<List<StockItem>> listStockItems({String query = ''}) async {
    final json = await _api.getJson(
      '/inventory/items',
      query: {'limit': 100, if (query.trim().isNotEmpty) 'q': query.trim()},
    );
    return Paged.fromJson(json, StockItem.fromJson).items;
  }

  @override
  Future<Uint8List> fileContent(FileInfo file) =>
      _api.getBytes(file.contentUrl);
}

/// The server API wrapped with the offline cache (MOB-04). Screens see only
/// [JobsRepository].
final jobsRepositoryProvider = Provider<JobsRepository>((ref) {
  final api = ref.watch(orgApiProvider);
  final owner = ownerKey(api.session.me.userId, api.session.org.organizationId);
  final network = ref.read(networkStatusProvider.notifier);
  return CachedJobsRepository(
    RemoteJobsRepository(api),
    JobsCache(ref.watch(localDatabaseProvider), owner),
    onReachable: (online) =>
        online ? network.reportOnline() : network.reportOffline(),
  );
});
