import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../core/app_theme.dart';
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
      // The next step of the job (Accept / Start work / Resume / Complete) is a
      // large button always in reach at the bottom of the screen.
      bottomNavigationBar: switch (bundle.value) {
        final b? when mainTransition(b.detail.transitions) != null =>
          _MainActionBar(
            bundle: b,
            action: mainTransition(b.detail.transitions)!,
            sending: _sending,
            onTransition: (a) => _transition(b, a),
          ),
        _ => null,
      },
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
        Text(
          d.title,
          style: theme.textTheme.titleLarge?.copyWith(
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: [
            StatusChip(status: d.status),
            LabelChip(
              style: priorityStyle(d.priority, theme.brightness),
              label: '${priorityLabel(d.priority)} priority',
            ),
            LabelChip(
              style: ChipStyle(
                icon: Icons.category_outlined,
                background: theme.colorScheme.surface,
                foreground: theme.colorScheme.onSurface,
                border: theme.colorScheme.outlineVariant,
              ),
              label: d.categoryName,
            ),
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
            icon: Icons.cloud_upload_outlined,
            title: 'Waiting to sync (not on the server yet)',
            children: [
              for (final item in queued) OutboxTile(item: item, zone: zone),
            ],
          ),
        _visitSection(d, zone),
        _Section(
          icon: Icons.place_outlined,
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
          icon: Icons.precision_manufacturing_outlined,
          title: 'Equipment',
          children: [
            Text(d.assetLabel ?? 'No equipment linked'),
            if (d.assetStatus != null) Text('Status: ${d.assetStatus}'),
          ],
        ),
        if (d.description.isNotEmpty)
          _Section(
            icon: Icons.report_problem_outlined,
            title: 'Problem',
            children: [Text(d.description)],
          ),
        _Section(
          icon: Icons.timer_outlined,
          title: 'SLA',
          children: [
            LabelChip(
              style: slaStyle(
                d.sla.status,
                theme.brightness,
                paused: d.sla.paused,
              ),
              label: d.sla.paused
                  ? 'SLA paused'
                  : 'SLA ${slaLabel(d.sla.status)}',
            ),
            const SizedBox(height: 6),
            Text(_slaText(d.sla, zone), key: const Key('job-sla')),
          ],
        ),
        _Section(
          icon: Icons.request_quote_outlined,
          title: 'Estimate',
          children: [
            if (b.currentEstimate == null)
              const _EmptyText('No estimate.')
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
          icon: Icons.photo_library_outlined,
          title: 'Work photos',
          children: [
            if (d.attachments.isEmpty)
              const _EmptyText('No photos yet.')
            else
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [for (final f in d.attachments) PhotoThumb(file: f)],
              ),
          ],
        ),
        _Section(
          icon: Icons.inventory_2_outlined,
          title: 'Materials used',
          children: [
            if (b.materials.isEmpty)
              const _EmptyText('Nothing written off.')
            else
              for (final m in b.materials)
                Text(
                  '${m.itemCode} ${m.itemName} × ${m.quantity} ${m.unit} — '
                  '${m.totalDisplay}',
                ),
          ],
        ),
        _Section(
          icon: Icons.sticky_note_2_outlined,
          title: 'Notes',
          children: [
            if (b.notes.isEmpty)
              const _EmptyText('No notes yet.')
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
          icon: Icons.history,
          title: 'History',
          children: [
            for (final t in d.timeline.reversed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(historyLine(t)),
                    Text(
                      formatDateTime(t.at, zone),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    if (t.body != null && t.body!.isNotEmpty)
                      Text(
                        '“${t.body}”',
                        style: theme.textTheme.bodySmall,
                        maxLines: 3,
                        overflow: TextOverflow.ellipsis,
                      ),
                  ],
                ),
              ),
          ],
        ),
        // Room so the last card is not hidden behind the bottom button.
        const SizedBox(height: 16),
      ],
    );
  }

  Widget _visitSection(JobDetail d, String zone) {
    final current = d.visit;
    final last = current == null ? d.lastVisit : null;
    final visit = current ?? last;
    return _Section(
      icon: Icons.event_outlined,
      title: 'Visit',
      children: [
        if (visit == null)
          const _EmptyText('No visit planned.')
        else ...[
          Text(
            formatRange(visit.startAt, visit.endAt, zone),
            key: const Key('visit-time'),
            style: Theme.of(context).textTheme.titleSmall,
          ),
          Text('Technician: ${visit.technicianName}'),
          const SizedBox(height: 6),
          LabelChip(
            key: const Key('visit-status'),
            style: visitStyle(visit.status, Theme.of(context).brightness),
            label: 'Visit ${visitStatusLabel(visit.status)}',
          ),
          if (current?.customerAnswer case final answer?) ...[
            const SizedBox(height: 12),
            _VisitAnswerLine(answer: answer, zone: zone),
          ],
        ],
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

/// "Note — Timur Technician": what happened and who did it (no duplicated
/// words, statuses in plain language).
String historyLine(TimelineEntry t) =>
    t.actorName == null ? t.title : '${t.title} — ${t.actorName}';

String visitStatusLabel(String status) =>
    status.toLowerCase().replaceAll('_', ' ');

/// The next step of the job, shown as the big bottom button: complete, start
/// or resume, accept. Decline and "Blocked" stay with the other actions.
AllowedAction? mainTransition(List<AllowedAction> transitions) {
  for (final to in const ['COMPLETED', 'IN_PROGRESS', 'ACCEPTED']) {
    for (final a in transitions) {
      if (a.toStatus == to) return a;
    }
  }
  return null;
}

IconData _actionIcon(String to) => switch (to) {
  'ACCEPTED' => Icons.thumb_up_alt_outlined,
  'IN_PROGRESS' => Icons.play_arrow_rounded,
  'COMPLETED' => Icons.check_circle_outline,
  _ => Icons.arrow_forward,
};

class _MainActionBar extends ConsumerWidget {
  const _MainActionBar({
    required this.bundle,
    required this.action,
    required this.sending,
    required this.onTransition,
  });

  final JobBundle bundle;
  final AllowedAction action;
  final String? sending;
  final void Function(AllowedAction) onTransition;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final d = bundle.detail;
    final to = action.toStatus!;
    final offline = isOffline(ref, cachedAt: bundle.cachedAt);
    final scheme = Theme.of(context).colorScheme;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: scheme.surface,
        border: Border(top: BorderSide(color: scheme.outlineVariant)),
      ),
      child: SafeArea(
        minimum: const EdgeInsets.fromLTRB(16, 12, 16, 12),
        child: FilledButton.icon(
          key: Key('action-$to'),
          style: FilledButton.styleFrom(
            minimumSize: const Size.fromHeight(56),
            textStyle: Theme.of(context).textTheme.titleMedium
                ?.copyWith(fontWeight: FontWeight.w600),
          ),
          onPressed: sending != null || offline
              ? null
              : () => onTransition(action),
          icon: sending == to
              ? const SizedBox.square(
                  dimension: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : Icon(_actionIcon(to)),
          label: Text(actionLabel(d.status, to)),
        ),
      ),
    );
  }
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
    final main = mainTransition(d.transitions);
    final buttons = <Widget>[
      for (final a in d.transitions)
        if (a != main)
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
    if (buttons.isEmpty && main == null) {
      return const Padding(
        padding: EdgeInsets.only(top: 12),
        child: Text(
          'No actions available for you right now.',
          key: Key('no-actions'),
        ),
      );
    }
    if (buttons.isEmpty && !(offline && onlineOnly)) {
      return const SizedBox.shrink();
    }
    return _Section(
      icon: Icons.touch_app_outlined,
      title: 'Actions',
      children: [
        Wrap(spacing: 8, runSpacing: 8, children: buttons),
        if (offline && onlineOnly) const OnlineOnlyNotice(text: onlineOnlyText),
      ],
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

/// "Nothing here" inside a section: quieter than the content around it.
class _EmptyText extends StatelessWidget {
  const _EmptyText(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Text(
      text,
      style: theme.textTheme.bodyMedium?.copyWith(
        color: theme.colorScheme.onSurfaceVariant,
      ),
    );
  }
}

/// Phase 14: what the customer answered about the planned visit, so the
/// technician does not drive to an empty site.
class _VisitAnswerLine extends StatelessWidget {
  const _VisitAnswerLine({required this.answer, required this.zone});

  final VisitAnswer answer;
  final String zone;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final start = answer.windowStart;
    final end = answer.windowEnd;
    final text = answer.confirmed
        ? 'Visit confirmed by customer'
        : start != null && end != null
        ? 'Customer asks to reschedule: ${formatRange(start, end, zone)}'
        : 'Customer asks to reschedule';
    final color = answer.confirmed
        ? theme.colorScheme.primary
        : theme.colorScheme.error;
    return Semantics(
      container: true,
      child: Column(
        key: const Key('visit-response'),
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                answer.confirmed
                    ? Icons.event_available_outlined
                    : Icons.event_busy_outlined,
                size: 20,
                color: color,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  text,
                  style: theme.textTheme.bodyMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
          if (!answer.confirmed)
            Padding(
              padding: const EdgeInsets.only(left: 28, top: 4),
              child: Text(
                'Wait for a new time from the dispatcher.',
                style: theme.textTheme.bodySmall,
              ),
            ),
          if (answer.comment case final comment?)
            Padding(
              padding: const EdgeInsets.only(left: 28, top: 4),
              child: Text('“$comment”', style: theme.textTheme.bodySmall),
            ),
        ],
      ),
    );
  }
}

/// One part of the job (Visit, Where, SLA, ...) as its own card with an icon.
class _Section extends StatelessWidget {
  const _Section({
    required this.icon,
    required this.title,
    required this.children,
  });

  final IconData icon;
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Semantics(
              header: true,
              child: Row(
                children: [
                  Icon(icon, size: 20, color: theme.colorScheme.primary),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      title,
                      style: theme.textTheme.titleSmall?.copyWith(
                        color: theme.colorScheme.primary,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            ...children,
          ],
        ),
      ),
    );
  }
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
