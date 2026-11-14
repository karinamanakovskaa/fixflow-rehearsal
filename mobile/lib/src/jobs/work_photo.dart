import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../core/ui_states.dart';
import '../photos/photo_source.dart';
import 'job_models.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';

/// Asks camera or gallery, uploads the photo as EVIDENCE of this visit and
/// refreshes the job. Returns true only after the server stored it.
Future<bool> addWorkPhoto(
  BuildContext context,
  WidgetRef ref,
  String jobId,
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

  // One command per photo: a retry re-sends the same client command id.
  final command = PhotoCommand(
    clientCommandId: const Uuid().v4(),
    bytes: photo.bytes,
    fileName: photo.fileName,
  );
  final repo = ref.read(jobsRepositoryProvider);
  while (true) {
    try {
      await _withProgress(
        context,
        'Uploading photo…',
        repo.uploadWorkPhoto(jobId, command),
      );
      if (!context.mounted) return true;
      refreshJob(ref, jobId);
      showSuccess(context, 'Work photo added');
      return true;
    } on Exception catch (e) {
      if (!context.mounted) return false;
      if (!await askRetry(context, e) || !context.mounted) return false;
    }
  }
}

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
