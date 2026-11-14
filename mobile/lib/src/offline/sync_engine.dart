import 'dart:io';

import '../core/api_error.dart';
import '../jobs/job_models.dart';
import '../jobs/jobs_repository.dart';
import 'outbox_store.dart';

/// What one sync run did.
class SyncReport {
  const SyncReport({
    this.sent = const [],
    this.conflicts = const [],
    this.failed = const [],
    this.stoppedOffline = false,
    this.stoppedUnauthorized = false,
  });

  /// Confirmed by the server and removed from the outbox.
  final List<OutboxItem> sent;
  final List<OutboxItem> conflicts;
  final List<OutboxItem> failed;

  /// The network went away during the run; the rest waits.
  final bool stoppedOffline;

  /// 401: the session ended. Nothing is lost; it is sent after sign-in.
  final bool stoppedUnauthorized;

  Set<String> get touchedJobs => {
    for (final i in [...sent, ...conflicts, ...failed]) i.jobId,
  };
}

/// Why the server refused a queued note/photo, in words for the technician
/// (MOB-07). The draft is kept until the technician decides.
String conflictReason(ApiFailure f) {
  switch (f.code) {
    case 'NOT_ASSIGNED_TECHNICIAN':
      return 'You are no longer assigned to this job (the dispatcher '
          'reassigned or unassigned it).';
    case 'REQUEST_FINAL':
      return 'The job was closed or canceled meanwhile.';
    case 'REQUEST_NOT_IN_PROGRESS':
      return 'Work photos are accepted only while the work is in progress; '
          'the job\'s status changed.';
    case 'IDEMPOTENCY_KEY_REUSED':
      return 'This command id was already used with other content. Edit and '
          'send it again.';
  }
  if (f.kind == FailureKind.notFound) {
    return 'This job is no longer available to you: it was reassigned to '
        'someone else, unassigned or removed.';
  }
  if (f.kind == FailureKind.forbidden) {
    return 'You are no longer allowed to add this to the job.';
  }
  return f.userMessage;
}

/// Sends the outbox to the server (MOB-06). Each item keeps its client
/// command id forever, so a repeated delivery (lost answer, app killed
/// mid-send, retry) creates exactly one note/photo on the server.
///
/// Order: inside one job, an item is never sent before an older item of
/// the same job that is still waiting for a decision. Other jobs go on.
class SyncEngine {
  SyncEngine(this._store, this._repo);

  final OutboxStore _store;
  final JobsRepository _repo;

  Future<SyncReport> run(String owner) async {
    final sent = <OutboxItem>[];
    final conflicts = <OutboxItem>[];
    final failed = <OutboxItem>[];
    final waitingJobs = <String>{};

    SyncReport report({bool offline = false, bool unauthorized = false}) =>
        SyncReport(
          sent: sent,
          conflicts: conflicts,
          failed: failed,
          stoppedOffline: offline,
          stoppedUnauthorized: unauthorized,
        );

    for (final item in await _store.list(owner)) {
      if (waitingJobs.contains(item.jobId)) continue;
      if (item.status == OutboxStatus.conflict) {
        waitingJobs.add(item.jobId);
        continue;
      }
      await _store.markSending(item.id);
      try {
        await _send(item);
        await _store.remove(item.id);
        sent.add(item);
      } on FileSystemException {
        const message = 'The photo file is missing on this phone.';
        await _store.markConflict(item.id, 'LOCAL_FILE_MISSING', message);
        conflicts.add(item);
        waitingJobs.add(item.jobId);
      } on Exception catch (e) {
        final f = ApiFailure.from(e);
        switch (f.kind) {
          case FailureKind.network || FailureKind.timeout:
            await _store.markPending(item.id);
            return report(offline: true);
          case FailureKind.unauthorized:
            await _store.markPending(item.id);
            return report(unauthorized: true);
          case FailureKind.forbidden ||
              FailureKind.notFound ||
              FailureKind.conflict ||
              FailureKind.validation:
            await _store.markConflict(item.id, f.code, conflictReason(f));
            conflicts.add(item);
            waitingJobs.add(item.jobId);
          case FailureKind.server ||
              FailureKind.rateLimited ||
              FailureKind.unexpected:
            await _store.markFailed(item.id, f.code, f.userMessage);
            failed.add(item);
            waitingJobs.add(item.jobId);
        }
      }
    }
    return report();
  }

  Future<void> _send(OutboxItem item) async {
    switch (item.kind) {
      case OutboxKind.note:
        await _repo.addNote(
          item.jobId,
          NoteCommand(
            clientCommandId: item.id,
            body: item.body!,
            visibility: item.visibility!,
          ),
        );
      case OutboxKind.photo:
        await _repo.uploadWorkPhoto(
          item.jobId,
          PhotoCommand(
            clientCommandId: item.id,
            bytes: _store.photoBytes(item),
            fileName: item.fileName ?? 'photo.jpg',
          ),
        );
    }
  }
}
