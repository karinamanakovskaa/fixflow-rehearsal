import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/ui_states.dart';
import '../offline/network_status.dart';
import '../offline/outbox_controller.dart';
import 'jobs_providers.dart';

/// A note goes into the outbox first (it survives an app restart), then to
/// the server right away if it is reachable (MOB-05/06).
class AddNoteScreen extends ConsumerStatefulWidget {
  const AddNoteScreen({super.key, required this.jobId, required this.jobTitle});

  final String jobId;
  final String jobTitle;

  @override
  ConsumerState<AddNoteScreen> createState() => _AddNoteScreenState();
}

class _AddNoteScreenState extends ConsumerState<AddNoteScreen> {
  final _body = TextEditingController();
  String _visibility = 'PUBLIC';
  bool _sending = false;
  String? _error;

  /// The outbox entry of this note once it was queued, and the content it
  /// was queued with. Same content again = retry with the same client
  /// command id (the server creates the note once); changed content = edit
  /// (a new id, same place in the queue).
  String? _itemId;
  (String, String)? _queuedContent;

  @override
  void dispose() {
    _body.dispose();
    super.dispose();
  }

  Future<SubmitOutcome> _submit(String text) async {
    final outbox = ref.read(outboxProvider.notifier);
    final id = _itemId;
    if (id != null) {
      try {
        return _queuedContent == (text, _visibility)
            ? await outbox.retry(id)
            : await outbox.editNote(id, body: text, visibility: _visibility);
      } on OutboxItemGone {
        // Deleted on the Pending sync screen meanwhile: queue it anew.
      }
    }
    return outbox.submitNote(
      jobId: widget.jobId,
      jobTitle: widget.jobTitle,
      body: text,
      visibility: _visibility,
    );
  }

  Future<void> _send() async {
    final text = _body.text.trim();
    if (text.isEmpty) {
      setState(() => _error = 'Write something first.');
      return;
    }
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      final outcome = await _submit(text);
      _itemId = outcome.itemId;
      _queuedContent = (text, _visibility);
      if (!mounted) return;
      switch (outcome) {
        case Sent():
          refreshJob(ref, widget.jobId);
          showSuccess(context, 'Note added');
          Navigator.of(context).pop();
        case Queued():
          showSuccess(
            context,
            'Saved on this phone. It is sent automatically when the '
            'connection is back (see Pending sync).',
          );
          Navigator.of(context).pop();
        case SendFailed(:final reason):
          setState(
            () => _error =
                '$reason The note is kept in Pending sync. Tap "Send" to '
                'retry.',
          );
        case SendConflict(:final reason):
          setState(
            () => _error =
                'Not sent: $reason The note is kept in Pending sync until '
                'you retry, edit or delete it.',
          );
      }
    } on Exception catch (e) {
      if (mounted) setState(() => _error = 'Not saved: $e');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final online = ref.watch(networkStatusProvider).online;
    return Scaffold(
      appBar: AppBar(title: const Text('Add note')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (!online)
            const Card(
              key: Key('note-offline'),
              child: ListTile(
                leading: Icon(Icons.cloud_off),
                title: Text(
                  'Offline: the note is saved on this phone and sent when '
                  'the connection is back.',
                ),
              ),
            ),
          TextField(
            key: const Key('note-body'),
            controller: _body,
            minLines: 3,
            maxLines: 10,
            maxLength: 5000,
            decoration: const InputDecoration(
              labelText: 'Note',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 8),
          SegmentedButton<String>(
            key: const Key('note-visibility'),
            segments: const [
              ButtonSegment(
                value: 'PUBLIC',
                label: Text('Public'),
                icon: Icon(Icons.people_outline),
              ),
              ButtonSegment(
                value: 'INTERNAL',
                label: Text('Internal'),
                icon: Icon(Icons.lock_outline),
              ),
            ],
            selected: {_visibility},
            onSelectionChanged: (s) => setState(() => _visibility = s.single),
          ),
          const SizedBox(height: 4),
          Text(
            _visibility == 'PUBLIC'
                ? 'The customer will see this note.'
                : 'Only staff will see this note.',
            style: theme.textTheme.bodySmall,
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(
              _error!,
              key: const Key('note-error'),
              style: TextStyle(color: theme.colorScheme.error),
            ),
          ],
          const SizedBox(height: 16),
          FilledButton(
            key: const Key('note-send'),
            onPressed: _sending ? null : _send,
            child: Text(
              _sending
                  ? 'Sending…'
                  : online
                  ? 'Send'
                  : 'Save offline',
            ),
          ),
        ],
      ),
    );
  }
}
