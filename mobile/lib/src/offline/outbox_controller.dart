import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../jobs/jobs_providers.dart';
import '../jobs/jobs_repository.dart';
import 'local_db.dart';
import 'network_status.dart';
import 'outbox_store.dart';
import 'sync_engine.dart';

final outboxStoreProvider = Provider<OutboxStore>(
  (ref) => OutboxStore(
    ref.watch(localDatabaseProvider),
    ref.watch(outboxPhotoDirProvider),
  ),
);

/// What happened to one note/photo right after the technician sent it.
sealed class SubmitOutcome {
  const SubmitOutcome(this.itemId);

  /// The outbox entry (= client command id) this outcome is about.
  final String itemId;
}

/// The server confirmed it.
class Sent extends SubmitOutcome {
  const Sent(super.itemId);
}

/// Saved on the phone; sent automatically when the server is reachable.
class Queued extends SubmitOutcome {
  const Queued(super.itemId);
}

/// The server had a problem (5xx). Kept; retried on the next sync.
class SendFailed extends SubmitOutcome {
  const SendFailed(super.itemId, this.reason);
  final String reason;
}

/// The server refused it (no longer assigned, job closed, …). Kept until
/// the technician decides: retry, edit or delete (MOB-07).
class SendConflict extends SubmitOutcome {
  const SendConflict(super.itemId, this.reason);
  final String reason;
}

/// The entry is no longer in the outbox (sent or deleted meanwhile).
class OutboxItemGone implements Exception {
  const OutboxItemGone();
}

/// The current user's outbox in the current organization, plus sync
/// (MOB-05/06/07). Every note and photo goes through here, online or not:
/// it is written to disk first, so nothing is lost if the app is killed,
/// and the order inside a job is the same with and without a network.
class OutboxController extends AsyncNotifier<List<OutboxItem>> {
  Future<SyncReport>? _running;

  OutboxStore get _store => ref.read(outboxStoreProvider);
  String? get _owner => ref.read(offlineOwnerProvider);

  @override
  Future<List<OutboxItem>> build() async {
    final owner = ref.watch(offlineOwnerProvider);
    if (owner == null) return const [];
    // Back online → send what waits (MOB-06).
    ref.listen(networkStatusProvider, (previous, next) {
      if (previous != null && !previous.online && next.online) {
        unawaited(syncNow());
      }
    });
    final items = await ref.watch(outboxStoreProvider).list(owner);
    if (items.any((i) => i.status != OutboxStatus.conflict)) {
      // App start with something waiting: send it if the server answers.
      Future.microtask(() async {
        if (!ref.mounted) return;
        final online = await ref.read(networkStatusProvider.notifier).probe();
        if (online && ref.mounted) await syncNow();
      });
    }
    return items;
  }

  Future<void> _reload() async {
    final owner = _owner;
    if (owner == null || !ref.mounted) return;
    final items = await _store.list(owner);
    if (ref.mounted) state = AsyncData(items);
  }

  /// One run at a time; a call during a run waits and runs again, so an
  /// item queued meanwhile is not skipped.
  Future<SyncReport> syncNow() async {
    while (_running != null) {
      await _running;
    }
    final owner = _owner;
    if (owner == null) return const SyncReport();
    final run = _sync(owner);
    _running = run;
    try {
      return await run;
    } finally {
      _running = null;
    }
  }

  Future<SyncReport> _sync(String owner) async {
    final report = await SyncEngine(
      _store,
      ref.read(jobsRepositoryProvider),
    ).run(owner);
    if (!ref.mounted) return report;
    // Fresh server state for every job that changed.
    for (final jobId in report.touchedJobs) {
      ref.invalidate(jobBundleProvider(jobId));
    }
    if (report.sent.isNotEmpty) ref.invalidate(jobsListProvider);
    await _reload();
    return report;
  }

  Future<SubmitOutcome> submitNote({
    required String jobId,
    required String jobTitle,
    required String body,
    required String visibility,
  }) async {
    final item = await _store.enqueueNote(
      id: const Uuid().v4(),
      owner: _requireOwner(),
      jobId: jobId,
      jobTitle: jobTitle,
      body: body,
      visibility: visibility,
    );
    return _deliver(item.id);
  }

  Future<SubmitOutcome> submitPhoto({
    required String jobId,
    required String jobTitle,
    required Uint8List bytes,
    required String fileName,
  }) async {
    final item = await _store.enqueuePhoto(
      id: const Uuid().v4(),
      owner: _requireOwner(),
      jobId: jobId,
      jobTitle: jobTitle,
      bytes: bytes,
      fileName: fileName,
    );
    return _deliver(item.id);
  }

  /// "Retry": the same command with the same id (never a duplicate).
  Future<SubmitOutcome> retry(String id) async {
    await _requireItem(id);
    await _store.requeue(id);
    return _deliver(id, force: true);
  }

  /// "Edit": new content → new client command id, same place in the queue.
  Future<SubmitOutcome> editNote(
    String id, {
    required String body,
    required String visibility,
  }) async {
    await _requireItem(id);
    final item = await _store.editNote(
      id,
      newId: const Uuid().v4(),
      body: body,
      visibility: visibility,
    );
    return _deliver(item.id, force: true);
  }

  /// "Delete": only on the technician's explicit decision.
  Future<void> delete(String id) async {
    await _store.remove(id);
    await _reload();
  }

  Future<SubmitOutcome> _deliver(String id, {bool force = false}) async {
    await _reload();
    // Known offline: do not wait for a timeout, the sync runs on reconnect.
    // A manual retry always tries the server (it is also a connection test).
    if (force || ref.read(networkStatusProvider).online) await syncNow();
    final item = await _store.get(id);
    if (item == null) return Sent(id);
    return switch (item.status) {
      OutboxStatus.conflict => SendConflict(id, item.errorMessage ?? ''),
      OutboxStatus.failed => SendFailed(id, item.errorMessage ?? ''),
      OutboxStatus.pending || OutboxStatus.sending => Queued(id),
    };
  }

  /// Retry/edit of an entry that was already sent or deleted must not
  /// report "sent": the caller learns it is gone.
  Future<void> _requireItem(String id) async {
    if (await _store.get(id) == null) throw const OutboxItemGone();
  }

  String _requireOwner() {
    final owner = _owner;
    if (owner == null) throw StateError('No signed-in organization');
    return owner;
  }
}

final outboxProvider =
    AsyncNotifierProvider<OutboxController, List<OutboxItem>>(
      OutboxController.new,
    );

/// The outbox entries of one job (shown on the job screen).
final jobOutboxProvider = Provider.family<List<OutboxItem>, String>(
  (ref, jobId) => [
    for (final i in ref.watch(outboxProvider).value ?? const <OutboxItem>[])
      if (i.jobId == jobId) i,
  ],
);
