import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/ui_states.dart';
import '../offline/outbox_controller.dart';
import '../photos/photo_source.dart';
import 'job_models.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';

/// Asks camera or gallery, queues the photo as EVIDENCE of this visit and
/// sends it if the server is reachable. Returns true only after the server
/// stored it; offline it stays in the outbox (MOB-05).
Future<bool> addWorkPhoto(
  BuildContext context,
  WidgetRef ref,
  String jobId,
  String jobTitle,
) async {
  final origin = await showModalBottomSheet<PhotoOrigin>(
    context: context,
    builder: (context) => SafeArea(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ListTile(
            key: const Key('photo-camera'),
            leading: const Icon(Icons.photo_camera),
            title: const Text('Take a photo'),
            onTap: () => Navigator.of(context).pop(PhotoOrigin.camera),
          ),
          ListTile(
            key: const Key('photo-gallery'),
            leading: const Icon(Icons.photo_library),
            title: const Text('Choose from gallery'),
            onTap: () => Navigator.of(context).pop(PhotoOrigin.gallery),
          ),
        ],
      ),
    ),
  );
  if (origin == null || !context.mounted) return false;

  final PickedPhoto? photo;
  try {
    photo = await ref.read(photoSourceProvider).pick(origin);
  } on Exception catch (e) {
    if (context.mounted) {
      await showFailureDialog(context, e, title: 'No photo');
    }
    return false;
  }
  if (photo == null || !context.mounted) return false;

  // The photo is saved in the outbox first (one client command id for its
  // whole life): "Retry" re-sends the same id, so the server stores it once.
  final outbox = ref.read(outboxProvider.notifier);
  var outcome = await _withProgress(
    context,
    'Saving photo…',
    outbox.submitPhoto(
      jobId: jobId,
      jobTitle: jobTitle,
      bytes: photo.bytes,
      fileName: photo.fileName,
    ),
  );
  while (true) {
    if (!context.mounted) return outcome is Sent;
    switch (outcome) {
      case Sent():
        refreshJob(ref, jobId);
        showSuccess(context, 'Work photo added');
        return true;
      case Queued():
        showSuccess(
          context,
          'Photo saved on this phone. It is sent automatically when the '
          'connection is back (see Pending sync).',
        );
        return false;
      case SendFailed(:final reason) || SendConflict(:final reason):
        final retry = await _askPhotoRetry(context, reason);
        if (!retry || !context.mounted) return false;
        try {
          outcome = await _withProgress(
            context,
            'Uploading photo…',
            outbox.retry(outcome.itemId),
          );
        } on OutboxItemGone {
          return false;
        }
    }
  }
}

Future<bool> _askPhotoRetry(BuildContext context, String reason) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        key: const Key('retry-dialog'),
        title: const Text('Photo not sent'),
        content: Text(
          '$reason\n\nThe photo is kept in Pending sync until you retry or '
          'delete it.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Later'),
          ),
          FilledButton(
            key: const Key('retry-button'),
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Retry'),
          ),
        ],
      ),
    ) ??
    false;

/// Shows a blocking progress dialog while [future] runs.
Future<T> _withProgress<T>(
  BuildContext context,
  String label,
  Future<T> future,
) async {
  final navigator = Navigator.of(context);
  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => PopScope(
      canPop: false,
      child: AlertDialog(
        content: Row(
          children: [
            const CircularProgressIndicator(),
            const SizedBox(width: 16),
            Expanded(child: Text(label)),
          ],
        ),
      ),
    ),
  );
  try {
    return await future;
  } finally {
    navigator.pop();
  }
}

/// A thumbnail loaded through the authorized file endpoint.
final _photoBytesProvider = FutureProvider.autoDispose.family(
  (ref, FileInfo file) => ref.watch(jobsRepositoryProvider).fileContent(file),
);

class PhotoThumb extends ConsumerWidget {
  const PhotoThumb({super.key, required this.file});

  final FileInfo file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bytes = ref.watch(_photoBytesProvider(file));
    return ClipRRect(
      borderRadius: BorderRadius.circular(8),
      child: SizedBox.square(
        dimension: 96,
        child: bytes.when(
          data: (data) => Image.memory(
            data,
            fit: BoxFit.cover,
            errorBuilder: (_, _, _) => const _PhotoPlaceholder(),
          ),
          error: (_, _) => const _PhotoPlaceholder(),
          loading: () => const Center(
            child: SizedBox.square(
              dimension: 20,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          ),
        ),
      ),
    );
  }
}

class _PhotoPlaceholder extends StatelessWidget {
  const _PhotoPlaceholder();

  @override
  Widget build(BuildContext context) => ColoredBox(
    color: Theme.of(context).colorScheme.surfaceContainerHighest,
    child: const Icon(Icons.broken_image_outlined),
  );
}
