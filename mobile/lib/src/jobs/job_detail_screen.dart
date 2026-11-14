import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../core/time_format.dart';
import '../core/ui_states.dart';
import '../offline/offline_widgets.dart';
import '../offline/outbox_controller.dart';
import '../offline/pending_sync_screen.dart';
import 'add_note_screen.dart';
import 'complete_job_screen.dart';
import 'job_models.dart';
import 'jobs_list_screen.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';
import 'use_material_screen.dart';
import 'work_photo.dart';

/// Codes after which the job on screen is stale: fetch it again.
const _staleCodes = {
  'STATUS_CHANGED',
  'ILLEGAL_TRANSITION',
  'NOT_ASSIGNED_TECHNICIAN',
  'ESTIMATE_NOT_APPROVED',
  'REQUEST_NOT_IN_PROGRESS',
};

/// MOB-02: everything about one job, with actions taken only from the
/// server's `allowed_actions`.
class JobDetailScreen extends ConsumerStatefulWidget {
  const JobDetailScreen({super.key, required this.id});

  final String id;

  @override
  ConsumerState<JobDetailScreen> createState() => _JobDetailScreenState();
}

class _JobDetailScreenState extends ConsumerState<JobDetailScreen> {
  /// Target status of the transition being sent (one at a time).
  String? _sending;

  Future<void> _transition(JobBundle bundle, AllowedAction action) async {
    final detail = bundle.detail;
    final to = action.toStatus!;
    if (to == 'COMPLETED') {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => CompleteJobScreen(jobId: detail.id),
        ),
      );
      return;
    }

    String? reason;
    String? note;
    if (to == 'TRIAGED') {
      final text = await _askText(
        title: 'Decline this job?',
        label: 'Reason (optional)',
        confirm: 'Decline',
        required: false,
      );
      if (text == null) return;
      reason = text.isEmpty ? null : text;
    } else if (action.reasonRequired) {
      reason = await _askText(
        title: to == 'BLOCKED' ? 'Why is the work blocked?' : 'Reason',
        label: 'Reason',
        confirm: to == 'BLOCKED' ? 'Block' : 'Send',
        required: true,
      );
      if (reason == null) return;
    } else if (action.noteRequired) {
      note = await _askText(
        title: to == 'IN_PROGRESS' ? 'Resume work' : 'Note',
        label: 'What changed? (required)',
        confirm: to == 'IN_PROGRESS' ? 'Resume' : 'Send',
        required: true,
      );
      if (note == null) return;
    }
    if (!mounted) return;

    setState(() => _sending = to);
    try {
      await ref
          .read(jobsRepositoryProvider)
          .transition(
            detail.id,
            TransitionCommand(
              toStatus: to,
              expectedStatus: detail.status,
              reason: reason,
              note: note,
            ),
          );
      if (!mounted) return;
      refreshJob(ref, detail.id);
      if (to == 'TRIAGED') {
        // A declined job is no longer mine: back to the list.
        Navigator.of(context).pop();
      }
      showSuccess(context, _doneText(detail.status, to));
    } on Exception catch (e) {
      if (!mounted) return;
      final failure = ApiFailure.from(e);
      if (_staleCodes.contains(failure.code)) refreshJob(ref, detail.id);
      // Nothing is in flight any more while the user reads the reason.
      setState(() => _sending = null);
      await showFailureDialog(context, failure);
    } finally {
      if (mounted) setState(() => _sending = null);
    }
  }

  Future<String?> _askText({
    required String title,
    required String label,
    required String confirm,
    required bool required,
  }) => showDialog<String>(
    context: context,
    builder: (_) => _TextDialog(
      title: title,
      label: label,
      confirm: confirm,
      required: required,
    ),
  );

  @override
  Widget build(BuildContext context) {
    final bundle = ref.watch(jobBundleProvider(widget.id));
    final zone = ref.watch(apiSessionProvider)?.org.timezone ?? 'Asia/Bishkek';
    return Scaffold(
      appBar: AppBar(
        title: const Text('Job'),
        actions: const [PendingSyncButton()],
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(jobBundleProvider(widget.id).future),
        child: bundle.when(
          skipLoadingOnRefresh: true,
          skipLoadingOnReload: true,
          loading: () => const LoadingView(label: 'Loading job…'),
          error: (e, _) => FailureView(
            error: e,
            onRetry: () => ref.invalidate(jobBundleProvider(widget.id)),
          ),
          data: (b) => _body(context, b, zone),
        ),
      ),
    );
  }

  Widget _body(BuildContext context, JobBundle b, String zone) {
    final d = b.detail;
    final theme = Theme.of(context);
    final lock = b.startLockReason;
    final queued = ref.watch(jobOutboxProvider(d.id));
    return ListView(
      key: const Key('job-detail'),
      padding: const EdgeInsets.all(16),
      children: [
        if (b.cachedAt != null) CachedAtLine(cachedAt: b.cachedAt!),
        Text(d.title, style: theme.textTheme.titleLarge),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          children: [
            StatusChip(status: d.status),
            Chip(label: Text('${priorityLabel(d.priority)} priority')),
            Chip(label: Text(d.categoryName)),
          ],
        ),
        if (lock != null)
          Card(
            key: const Key('start-locked'),
            color: theme.colorScheme.tertiaryContainer,
            child: ListTile(
              leading: const Icon(Icons.lock_clock),
              title: Text(lock),
            ),
          ),
        _ActionsBar(
          bundle: b,
          sending: _sending,
          onTransition: (a) => _transition(b, a),
        ),
        if (queued.isNotEmpty)
          _Section(
            title: 'Waiting to sync (not on the server yet)',
            children: [
              for (final item in queued) OutboxTile(item: item, zone: zone),
            ],
          ),
        _Section(
          title: 'Visit',
          children: [
            if (d.visit == null)
              const Text('No active visit.')
            else ...[
              Text(
                formatRange(d.visit!.startAt, d.visit!.endAt, zone),
                key: const Key('visit-time'),
              ),
              Text(
                'Technician: ${d.visit!.technicianName} · '
                'visit ${d.visit!.status.toLowerCase().replaceAll('_', ' ')}',
              ),
            ],
          ],
        ),
        _Section(
          title: 'Where',
          children: [
            Text(d.propertyName, style: theme.textTheme.titleSmall),
            Text(d.address, key: const Key('job-address')),
            if (d.accessInstructions.isNotEmpty)
              Text('Access: ${d.accessInstructions}'),
            if (d.customerName != null) Text('Customer: ${d.customerName}'),
          ],
        ),
        _Section(
          title: 'Equipment',
          children: [
            Text(d.assetLabel ?? 'No equipment linked'),
            if (d.assetStatus != null) Text('Status: ${d.assetStatus}'),
          ],
        ),
        if (d.description.isNotEmpty)
          _Section(title: 'Problem', children: [Text(d.description)]),
        _Section(
          title: 'SLA',
          children: [Text(_slaText(d.sla, zone), key: const Key('job-sla'))],
        ),
        _Section(
          title: 'Estimate',
          children: [
            if (b.currentEstimate == null)
              const Text('No estimate.')
            else ...[
              Text(
                'v${b.currentEstimate!.version} · '
                '${estimateStatusLabel(b.currentEstimate!.status)} · '
                '${b.currentEstimate!.totalDisplay}',
                key: const Key('job-estimate'),
              ),
              for (final line in b.currentEstimate!.lines)
                Text(
                  '• ${line.description} × ${line.quantity} — '
                  '${line.lineTotalDisplay}',
                ),
              Text('Labor: ${b.currentEstimate!.laborTotalDisplay}'),
            ],
          ],
        ),
        _Section(
          title: 'Work photos',
          children: [
            if (d.attachments.isEmpty)
              const Text('No photos yet.')
            else
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [for (final f in d.attachments) PhotoThumb(file: f)],
              ),
          ],
        ),
        _Section(
          title: 'Materials used',
          children: [
            if (b.materials.isEmpty)
              const Text('Nothing written off.')
            else
              for (final m in b.materials)
                Text(
                  '${m.itemCode} ${m.itemName} × ${m.quantity} ${m.unit} — '
                  '${m.totalDisplay}',
                ),
          ],
        ),
        _Section(
          title: 'Notes',
          children: [
            if (b.notes.isEmpty)
              const Text('No notes yet.')
            else
              for (final n in b.notes)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(n.body),
                  subtitle: Text(
                    '${n.authorName} · ${formatDateTime(n.createdAt, zone)} · '
                    '${n.visibility == 'INTERNAL' ? 'internal' : 'public'}',
                  ),
                ),
          ],
        ),
        _Section(
          title: 'History',
          children: [
            for (final t in d.timeline.reversed)
              Text(
                '${formatDateTime(t.at, zone)} · ${t.summary}'
                '${t.actorName == null ? '' : ' (${t.actorName})'}',
              ),
          ],
        ),
      ],
    );
  }

  static String _slaText(Sla sla, String zone) {
    final due = sla.dueAt;
    final state = slaLabel(sla.status);
    if (sla.isFinal) return '$state (final)';
    if (sla.paused) return '$state · paused while the estimate is pending';
    if (due == null) return state;
    final left = sla.remainingSeconds >= 0
        ? '${formatDuration(sla.remainingSeconds)} of working time left'
        : 'overdue by ${formatDuration(sla.remainingSeconds)}';
    return '$state · due ${formatDateTime(due, zone)} · $left';
  }

  static String _doneText(String from, String to) => switch (to) {
    'ACCEPTED' => 'Job accepted',
    'TRIAGED' => 'Job declined',
    'IN_PROGRESS' => from == 'BLOCKED' ? 'Work resumed' : 'Work started',
    'BLOCKED' => 'Job marked as blocked',
    _ => 'Status changed to ${statusLabel(to)}',
  };
}

String actionLabel(String from, String to) => switch (to) {
  'ACCEPTED' => 'Accept',
  'TRIAGED' => 'Decline',
  'IN_PROGRESS' => from == 'BLOCKED' ? 'Resume' : 'Start work',
  'BLOCKED' => 'Blocked',
  'COMPLETED' => 'Complete',
  _ => statusLabel(to),
};

class _ActionsBar extends ConsumerWidget {
  const _ActionsBar({
    required this.bundle,
    required this.sending,
    required this.onTransition,
  });

  final JobBundle bundle;
  final String? sending;
  final void Function(AllowedAction) onTransition;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final d = bundle.detail;
    final busy = sending != null;
    // MOB-08: these are decided by the server at that moment; offline they
    // stay visible but disabled, with the reason below.
    final offline = isOffline(ref, cachedAt: bundle.cachedAt);
    final onlineOnly = d.transitions.isNotEmpty || d.can('use_material');
    final buttons = <Widget>[
      for (final a in d.transitions)
        _button(
          key: Key('action-${a.toStatus}'),
          label: actionLabel(d.status, a.toStatus!),
          loading: sending == a.toStatus,
          primary: a.toStatus != 'TRIAGED',
          onPressed: busy || offline ? null : () => onTransition(a),
        ),
      if (d.can('add_note'))
        _button(
          key: const Key('action-add-note'),
          label: 'Add note',
          onPressed: busy
              ? null
              : () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) =>
                        AddNoteScreen(jobId: d.id, jobTitle: d.title),
                  ),
                ),
        ),
      if (d.acceptsWorkPhotos)
        _button(
          key: const Key('action-add-photo'),
          label: 'Add work photo',
          onPressed: busy
              ? null
              : () => addWorkPhoto(context, ref, d.id, d.title),
        ),
      if (d.can('use_material'))
        _button(
          key: const Key('action-use-material'),
          label: 'Use material',
          onPressed: busy || offline
              ? null
              : () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => UseMaterialScreen(jobId: d.id),
                  ),
                ),
        ),
    ];
    if (buttons.isEmpty) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 8),
        child: Text(
          'No actions available for you right now.',
          key: Key('no-actions'),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(spacing: 8, runSpacing: 8, children: buttons),
          if (offline && onlineOnly)
            const OnlineOnlyNotice(text: onlineOnlyText),
        ],
      ),
    );
  }

  Widget _button({
    required Key key,
    required String label,
    required VoidCallback? onPressed,
    bool primary = false,
    bool loading = false,
  }) {
    final child = loading
        ? const SizedBox.square(
            dimension: 18,
            child: CircularProgressIndicator(strokeWidth: 2),
          )
        : Text(label);
    return primary
        ? FilledButton(key: key, onPressed: onPressed, child: child)
        : OutlinedButton(key: key, onPressed: onPressed, child: child);
  }
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: Theme.of(context).textTheme.labelLarge
              ?.copyWith(color: Theme.of(context).colorScheme.primary),
        ),
        const SizedBox(height: 4),
        ...children,
      ],
    ),
  );
}

class _TextDialog extends StatefulWidget {
  const _TextDialog({
    required this.title,
    required this.label,
    required this.confirm,
    required this.required,
  });

  final String title;
  final String label;
  final String confirm;
  final bool required;

  @override
  State<_TextDialog> createState() => _TextDialogState();
}

class _TextDialogState extends State<_TextDialog> {
  final _controller = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final text = _controller.text.trim();
    if (widget.required && text.isEmpty) {
      setState(() => _error = 'Required');
      return;
    }
    Navigator.of(context).pop(text);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: TextField(
      key: const Key('dialog-text'),
      controller: _controller,
      autofocus: true,
      maxLines: 3,
      maxLength: 1000,
      decoration: InputDecoration(labelText: widget.label, errorText: _error),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      FilledButton(
        key: const Key('dialog-confirm'),
        onPressed: _submit,
        child: Text(widget.confirm),
      ),
    ],
  );
}
