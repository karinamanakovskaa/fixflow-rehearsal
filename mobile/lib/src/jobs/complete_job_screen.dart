import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_error.dart';
import '../core/ui_states.dart';
import '../offline/offline_widgets.dart';
import 'job_models.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';
import 'work_photo.dart';

/// Server rule (LIFE-05), checked here before anything is sent.
const minFinalNoteLength = 20;

/// Completing a job: a final note of at least 20 characters and a work photo
/// of this visit. Both are checked on screen first; the server checks again.
class CompleteJobScreen extends ConsumerStatefulWidget {
  const CompleteJobScreen({super.key, required this.jobId});

  final String jobId;

  @override
  ConsumerState<CompleteJobScreen> createState() => _CompleteJobScreenState();
}

class _CompleteJobScreenState extends ConsumerState<CompleteJobScreen> {
  final _note = TextEditingController();
  bool _submitted = false;
  bool _sending = false;
  String? _serverError;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  int get _noteLength => _note.text.trim().length;

  Future<void> _submit(JobDetail detail) async {
    setState(() {
      _submitted = true;
      _serverError = null;
    });
    final hasPhoto = detail.visit?.hasCompletionPhoto ?? false;
    if (_noteLength < minFinalNoteLength || !hasPhoto) return;

    setState(() => _sending = true);
    try {
      await ref
          .read(jobsRepositoryProvider)
          .transition(
            detail.id,
            TransitionCommand(
              toStatus: 'COMPLETED',
              expectedStatus: detail.status,
              note: _note.text.trim(),
            ),
          );
      if (!mounted) return;
      refreshJob(ref, detail.id);
      showSuccess(context, 'Job completed');
      Navigator.of(context).pop();
    } on Exception catch (e) {
      if (!mounted) return;
      final failure = ApiFailure.from(e);
      // The server disagreed (e.g. the photo check): show it, stay here.
      refreshJob(ref, detail.id);
      setState(() => _serverError = failure.userMessage);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bundle = ref.watch(jobBundleProvider(widget.jobId));
    return Scaffold(
      appBar: AppBar(title: const Text('Complete job')),
      body: bundle.when(
        skipLoadingOnRefresh: true,
        skipLoadingOnReload: true,
        loading: () => const LoadingView(),
        error: (e, _) => FailureView(
          error: e,
          onRetry: () => ref.invalidate(jobBundleProvider(widget.jobId)),
        ),
        data: (b) =>
            _form(context, b.detail, isOffline(ref, cachedAt: b.cachedAt)),
      ),
    );
  }

  Widget _form(BuildContext context, JobDetail detail, bool offline) {
    final theme = Theme.of(context);
    final hasPhoto = detail.visit?.hasCompletionPhoto ?? false;
    // MOB-08: completing is checked by the server at that moment.
    final canComplete = detail.transitionTo('COMPLETED') != null && !offline;
    final noteError = _submitted && _noteLength < minFinalNoteLength
        ? 'At least $minFinalNoteLength characters '
              '(now $_noteLength). Describe what was done.'
        : null;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(detail.title, style: theme.textTheme.titleMedium),
        const SizedBox(height: 16),
        if (offline)
          const OnlineOnlyNotice(
            text:
                'Offline: completing needs a connection. The server checks '
                'the final note and a work photo that it has already '
                'received; a photo waiting in Pending sync does not count yet.',
          )
        else if (!canComplete)
          const Card(
            key: Key('complete-not-allowed'),
            child: ListTile(
              leading: Icon(Icons.info_outline),
              title: Text(
                'Completing is not possible in the current status. '
                'Go back and refresh the job.',
              ),
            ),
          ),
        TextField(
          key: const Key('final-note'),
          controller: _note,
          minLines: 3,
          maxLines: 8,
          maxLength: 5000,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(
            labelText: 'Final note (what was done)',
            helperText: '$_noteLength / $minFinalNoteLength characters minimum',
            errorText: noteError,
            border: const OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          key: const Key('photo-status'),
          child: ListTile(
            leading: Icon(
              hasPhoto ? Icons.check_circle : Icons.photo_camera_outlined,
              color: hasPhoto ? Colors.green : theme.colorScheme.error,
            ),
            title: Text(
              hasPhoto
                  ? 'Work photo of this visit: added'
                  : 'Add at least one photo of the work from this visit',
            ),
            subtitle: _submitted && !hasPhoto
                ? Text(
                    'A photo is required before completing.',
                    key: const Key('photo-error'),
                    style: TextStyle(color: theme.colorScheme.error),
                  )
                : null,
            trailing: hasPhoto
                ? null
                : TextButton(
                    key: const Key('complete-add-photo'),
                    onPressed: _sending
                        ? null
                        : () => addWorkPhoto(
                            context,
                            ref,
                            detail.id,
                            detail.title,
                          ),
                    child: const Text('Add photo'),
                  ),
          ),
        ),
        if (_serverError != null)
          Card(
            key: const Key('complete-server-error'),
            color: theme.colorScheme.errorContainer,
            child: ListTile(
              leading: const Icon(Icons.error_outline),
              title: const Text('Not completed'),
              subtitle: Text(_serverError!),
            ),
          ),
        const SizedBox(height: 16),
        FilledButton.icon(
          key: const Key('complete-submit'),
          onPressed: _sending || !canComplete ? null : () => _submit(detail),
          icon: _sending
              ? const SizedBox.square(
                  dimension: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Icon(Icons.task_alt),
          label: const Text('Complete job'),
        ),
      ],
    );
  }
}
