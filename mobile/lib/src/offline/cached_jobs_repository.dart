import 'dart:typed_data';

import '../core/api_error.dart';
import '../core/json.dart';
import '../jobs/job_models.dart';
import '../jobs/jobs_repository.dart';
import 'jobs_cache.dart';

/// [JobsRepository] with an offline copy (MOB-04), as a decorator around
/// the server API: the screens do not change.
///
/// - Reads go to the server first; a good answer is saved in SQLite.
///   Without a network the saved answer is returned with `cachedAt`, so
///   the screen says "offline, updated at …". Nothing cached → the
///   original network error (never an empty list pretending to be real).
/// - A 403/404 for a job deletes its cached copy: access is gone.
/// - Writes are never answered from the cache. Notes and photos go through
///   the outbox (`OutboxController`); accept, status changes and write-offs
///   need the server at that moment (MOB-08) and fail with a network error.
class CachedJobsRepository implements JobsRepository {
  CachedJobsRepository(
    this._remote,
    this._cache, {
    required this.onReachable,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final RemoteJobsRepository _remote;
  final JobsCache _cache;
  final DateTime Function() _clock;

  /// Told after every call whether the server answered at all.
  final void Function(bool online) onReachable;

  static bool _isOffline(ApiFailure f) =>
      f.kind == FailureKind.network || f.kind == FailureKind.timeout;

  /// Runs [call] and reports reachability; rethrows every failure.
  Future<T> _track<T>(Future<T> Function() call) async {
    try {
      final result = await call();
      onReachable(true);
      return result;
    } on ApiFailure catch (f) {
      onReachable(!_isOffline(f));
      rethrow;
    }
  }

  @override
  Future<Paged<JobSummary>> listJobs(
    JobFilter filter, {
    int offset = 0,
    int limit = 20,
  }) async {
    final key = JobsCache.listKey(filter.name);
    try {
      final json = await _track(
        () => _remote.listJobsJson(filter, offset: offset, limit: limit),
      );
      // Only the first page is kept: that is what opens without a network.
      if (offset == 0) await _cache.put(key, json, _clock());
      return Paged.fromJson(json, JobSummary.fromJson);
    } on ApiFailure catch (f) {
      if (!_isOffline(f) || offset != 0) rethrow;
      final cached = await _cache.get(key);
      if (cached == null) rethrow;
      return Paged.fromJson(
        cached.json,
        JobSummary.fromJson,
        cachedAt: cached.syncedAt,
      );
    }
  }

  @override
  Future<JobBundle> loadJob(String id) async {
    final key = JobsCache.jobKey(id);
    try {
      final json = await _track(() => _remote.loadJobJson(id));
      await _cache.put(key, json, _clock());
      return JobBundle.fromJson(json);
    } on ApiFailure catch (f) {
      if (f.kind == FailureKind.notFound || f.kind == FailureKind.forbidden) {
        await _cache.remove(key);
      }
      if (!_isOffline(f)) rethrow;
      final cached = await _cache.get(key);
      if (cached == null) rethrow;
      return JobBundle.fromJson(cached.json, cachedAt: cached.syncedAt);
    }
  }

  @override
  Future<JobDetail> transition(String id, TransitionCommand command) =>
      _track(() => _remote.transition(id, command));

  @override
  Future<Note> addNote(String id, NoteCommand command) =>
      _track(() => _remote.addNote(id, command));

  @override
  Future<FileInfo> uploadWorkPhoto(String id, PhotoCommand command) =>
      _track(() => _remote.uploadWorkPhoto(id, command));

  @override
  Future<MaterialUsage> useMaterial(String id, MaterialCommand command) =>
      _track(() => _remote.useMaterial(id, command));

  @override
  Future<List<StockItem>> listStockItems({String query = ''}) =>
      _track(() => _remote.listStockItems(query: query));

  @override
  Future<Uint8List> fileContent(FileInfo file) =>
      _track(() => _remote.fileContent(file));
}
