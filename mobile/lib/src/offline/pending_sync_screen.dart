import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/time_format.dart';
import '../core/ui_states.dart';
import 'network_status.dart';
import 'outbox_controller.dart';
import 'outbox_store.dart';
import 'sync_engine.dart';

/// MOB-05/07: everything the server has not confirmed yet, with the time it
/// was queued, its state and the technician's choices: retry, edit, delete.
class PendingSyncScreen extends ConsumerStatefulWidget {
  const PendingSyncScreen({super.key});

  @override
  ConsumerState<PendingSyncScreen> createState() => _PendingSyncScreenState();
}

class _PendingSyncScreenState extends ConsumerState<PendingSyncScreen> {
  bool _syncing = false;

  Future<void> _syncNow() async {
    setState(() => _syncing = true);
    try {
      final online = await ref.read(networkStatusProvider.notifier).probe();
      if (!mounted) return;
      if (!online) {
        showSuccess(context, 'Still offline. Nothing was sent.');
        return;
      }
      final report = await ref.read(outboxProvider.notifier).syncNow();
      if (!mounted) return;
      showSuccess(context, _reportText(report));
    } finally {
      if (mounted) setState(() => _syncing = false);
    }
  }

  static String _reportText(SyncReport report) {
    final parts = <String>[
      if (report.sent.isNotEmpty) 'Sent: ${report.sent.length}',
      if (report.conflicts.isNotEmpty)
        'Need your decision: ${report.conflicts.length}',
      if (report.failed.isNotEmpty) 'Server problem: ${report.failed.length}',
      if (report.stoppedOffline) 'The connection was lost',
    ];
    return parts.isEmpty ? 'Nothing to send.' : parts.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final outbox = ref.watch(outboxProvider);
    final zone = ref.watch(apiSessionProvider)?.org.timezone ?? 'Asia/Bishkek';
    return Scaffold(
      appBar: AppBar(
        title: const Text('Pending sync'),
        actions: [
          TextButton.icon(
            key: const Key('sync-now'),
            onPressed: _syncing ? null : _syncNow,
            icon: _syncing
                ? const SizedBox.square(
                    dimension: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.sync),
            label: const Text('Sync now'),
          ),
        ],
      ),
      body: outbox.when(
        loading: () => const LoadingView(),
        error: (e, _) => FailureView(error: e),
        data: (items) => items.isEmpty
            ? const EmptyView(
                title: 'Nothing waiting',
                message: 'Every note and photo was confirmed by the server.',
              )
            : ListView(
                key: const Key('pending-list'),
                padding: const EdgeInsets.all(8),
                children: [
                  for (final item in items)
                    OutboxTile(item: item, zone: zone, showJob: true),
                ],
              ),
      ),
    );
  }
}

String outboxStatusLabel(OutboxStatus s) => switch (s) {
  OutboxStatus.pending => 'Waiting to be sent',
  OutboxStatus.sending => 'Sending…',
  OutboxStatus.failed => 'Server problem, sent again on the next sync',
  OutboxStatus.conflict => 'Conflict: needs your decision',
};

/// One outbox entry with its actions (also used on the job screen).
class OutboxTile extends ConsumerStatefulWidget {
  const OutboxTile({
    super.key,
    required this.item,
    required this.zone,
    this.showJob = false,
  });

  final OutboxItem item;
  final String zone;
  final bool showJob;

  @override
  ConsumerState<OutboxTile> createState() => _OutboxTileState();
}

class _OutboxTileState extends ConsumerState<OutboxTile> {
  bool _busy = false;

  OutboxController get _outbox => ref.read(outboxProvider.notifier);

  Future<void> _run(Future<SubmitOutcome> Function() action) async {
    setState(() => _busy = true);
    try {
      final outcome = await action();
      if (!mounted) return;
      showSuccess(context, switch (outcome) {
        Sent() => 'Sent to the server',
        Queued() => 'Saved. It is sent when the connection is back.',
        SendFailed(:final reason) => 'Not sent: $reason',
        SendConflict(:final reason) => 'Not sent: $reason',
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _edit() async {
    final result = await showDialog<(String, String)>(
      context: context,
      builder: (_) => EditNoteDialog(
        body: widget.item.body ?? '',
        visibility: widget.item.visibility ?? 'PUBLIC',
      ),
    );
    if (result == null || !mounted) return;
    await _run(
      () => _outbox.editNote(
        widget.item.id,
        body: result.$1,
        visibility: result.$2,
      ),
    );
  }

  Future<void> _delete() async {
    final what = widget.item.kind == OutboxKind.note ? 'note' : 'photo';
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Delete this $what?'),
        content: Text(
          'It was never accepted by the server. After deleting, it is gone '
          'from this phone too.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Keep'),
          ),
          FilledButton(
            key: const Key('confirm-delete-draft'),
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    await _outbox.delete(widget.item.id);
    if (mounted) showSuccess(context, 'Deleted from this phone');
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final theme = Theme.of(context);
    final isNote = item.kind == OutboxKind.note;
    final problem =
        item.status == OutboxStatus.conflict ||
        item.status == OutboxStatus.failed;
    final busy = _busy || item.status == OutboxStatus.sending;
    return Card(
      key: Key('outbox-${item.id}'),
      color: item.status == OutboxStatus.conflict
          ? theme.colorScheme.errorContainer
          : null,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(isNote ? Icons.sticky_note_2_outlined : Icons.photo),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    isNote
                        ? '${item.visibility == 'INTERNAL' ? 'Internal' : 'Public'} note'
                        : 'Work photo (${item.fileName ?? 'photo'})',
                    style: theme.textTheme.titleSmall,
                  ),
                ),
              ],
            ),
            if (isNote && item.body != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  item.body!,
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            const SizedBox(height: 4),
            if (widget.showJob) Text('Job: ${item.jobTitle}'),
            Text(
              'Queued at ${formatDateTime(item.createdAt, widget.zone)}',
              style: theme.textTheme.bodySmall,
            ),
            Text(
              outboxStatusLabel(item.status),
              key: Key('outbox-status-${item.id}'),
              style: theme.textTheme.bodySmall?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            if (problem && item.errorMessage != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  item.errorMessage!,
                  key: Key('outbox-reason-${item.id}'),
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ),
            OverflowBar(
              alignment: MainAxisAlignment.end,
              children: [
                TextButton(
                  key: Key('outbox-retry-${item.id}'),
                  onPressed: busy
                      ? null
                      : () => _run(() => _outbox.retry(item.id)),
                  child: const Text('Retry'),
                ),
                if (isNote)
                  TextButton(
                    key: Key('outbox-edit-${item.id}'),
                    onPressed: busy ? null : _edit,
                    child: const Text('Edit'),
                  ),
                TextButton(
                  key: Key('outbox-delete-${item.id}'),
                  onPressed: busy ? null : _delete,
                  child: const Text('Delete'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Changes a queued note; returns (body, visibility).
class EditNoteDialog extends StatefulWidget {
  const EditNoteDialog({
    super.key,
    required this.body,
    required this.visibility,
  });

  final String body;
  final String visibility;

  @override
  State<EditNoteDialog> createState() => _EditNoteDialogState();
}

class _EditNoteDialogState extends State<EditNoteDialog> {
  late final _controller = TextEditingController(text: widget.body);
  late String _visibility = widget.visibility;
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _save() {
    final text = _controller.text.trim();
    if (text.isEmpty) {
      setState(() => _error = 'Write something first.');
      return;
    }
    Navigator.of(context).pop((text, _visibility));
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Edit note'),
    content: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        TextField(
          key: const Key('edit-note-body'),
          controller: _controller,
          minLines: 2,
          maxLines: 6,
          maxLength: 5000,
          decoration: InputDecoration(labelText: 'Note', errorText: _error),
        ),
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'PUBLIC', label: Text('Public')),
            ButtonSegment(value: 'INTERNAL', label: Text('Internal')),
          ],
          selected: {_visibility},
          onSelectionChanged: (s) => setState(() => _visibility = s.single),
        ),
      ],
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      FilledButton(
        key: const Key('edit-note-save'),
        onPressed: _save,
        child: const Text('Save and send'),
      ),
    ],
  );
}
