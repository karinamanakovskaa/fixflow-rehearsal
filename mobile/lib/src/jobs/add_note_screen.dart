import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../core/api_error.dart';
import '../core/ui_states.dart';
import 'job_models.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';

class AddNoteScreen extends ConsumerStatefulWidget {
  const AddNoteScreen({super.key, required this.jobId});

  final String jobId;

  @override
  ConsumerState<AddNoteScreen> createState() => _AddNoteScreenState();
}

class _AddNoteScreenState extends ConsumerState<AddNoteScreen> {
  final _body = TextEditingController();
  String _visibility = 'PUBLIC';
  bool _sending = false;
  String? _error;

  /// Kept while the content stays the same: a retry after a lost answer
  /// re-sends the same id and the server creates the note only once.
  NoteCommand? _command;

  @override
  void dispose() {
    _body.dispose();
    super.dispose();
  }

  void _contentChanged() => _command = null;

  Future<void> _send() async {
    final text = _body.text.trim();
    if (text.isEmpty) {
      setState(() => _error = 'Write something first.');
      return;
    }
    final command = _command ??= NoteCommand(
      clientCommandId: const Uuid().v4(),
      body: text,
      visibility: _visibility,
    );
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await ref.read(jobsRepositoryProvider).addNote(widget.jobId, command);
      if (!mounted) return;
      refreshJob(ref, widget.jobId);
      showSuccess(context, 'Note added');
      Navigator.of(context).pop();
    } on Exception catch (e) {
      if (!mounted) return;
      final failure = ApiFailure.from(e);
      setState(() {
        _error = failure.isRetryable
            ? '${failure.userMessage} Tap "Send" to retry.'
            : failure.userMessage;
      });
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Add note')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            key: const Key('note-body'),
            controller: _body,
            minLines: 3,
            maxLines: 10,
            maxLength: 5000,
            onChanged: (_) => _contentChanged(),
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
            onSelectionChanged: (s) => setState(() {
              _visibility = s.single;
              _contentChanged();
            }),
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
            child: Text(_sending ? 'Sending…' : 'Send'),
          ),
        ],
      ),
    );
  }
}
