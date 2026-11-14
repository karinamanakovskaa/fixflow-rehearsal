import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/time_format.dart';
import 'network_status.dart';
import 'outbox_controller.dart';
import 'outbox_store.dart';
import 'pending_sync_screen.dart';

/// Offline when the network check says so, or when the screen is showing
/// the phone's copy (the server did not answer the last load).
bool isOffline(WidgetRef ref, {DateTime? cachedAt}) =>
    !ref.watch(networkStatusProvider).online || cachedAt != null;

/// Shown on top of the signed-in app while the API cannot be reached.
class OfflineBanner extends ConsumerWidget {
  const OfflineBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (ref.watch(networkStatusProvider).online) return const SizedBox();
    final scheme = Theme.of(context).colorScheme;
    return Material(
      key: const Key('offline-banner'),
      color: scheme.tertiaryContainer,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 8, 4),
        child: Row(
          children: [
            Icon(Icons.cloud_off, color: scheme.onTertiaryContainer),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                'Offline. You see the jobs saved on this phone. Notes and '
                'photos are kept here and sent when the connection is back.',
                style: TextStyle(color: scheme.onTertiaryContainer),
              ),
            ),
            TextButton(
              key: const Key('offline-check'),
              onPressed: () => ref.read(networkStatusProvider.notifier).probe(),
              child: const Text('Check'),
            ),
          ],
        ),
      ),
    );
  }
}

/// "Offline copy · updated at …" under a list or a job.
class CachedAtLine extends ConsumerWidget {
  const CachedAtLine({super.key, required this.cachedAt});

  final DateTime cachedAt;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final zone = ref.watch(apiSessionProvider)?.org.timezone ?? 'Asia/Bishkek';
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      child: Text(
        'Offline copy · updated at ${formatDateTime(cachedAt, zone)}',
        key: const Key('cached-at'),
        style: Theme.of(context).textTheme.bodySmall,
      ),
    );
  }
}

/// Why an action is missing offline (MOB-08).
class OnlineOnlyNotice extends StatelessWidget {
  const OnlineOnlyNotice({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) => Card(
    color: Theme.of(context).colorScheme.surfaceContainerHighest,
    child: ListTile(
      leading: const Icon(Icons.wifi_off),
      title: Text(text, key: const Key('offline-actions-note')),
    ),
  );
}

const onlineOnlyText =
    'Offline: accepting, declining, starting, blocking, completing and '
    'writing off materials need a connection, because the server checks '
    'them at that moment. Notes and photos can be added and are sent later.';

/// App-bar button to the Pending sync screen, with the number of entries.
class PendingSyncButton extends ConsumerWidget {
  const PendingSyncButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final items = ref.watch(outboxProvider).value ?? const <OutboxItem>[];
    final conflicts = items
        .where((i) => i.status == OutboxStatus.conflict)
        .length;
    return IconButton(
      key: const Key('pending-sync'),
      tooltip: 'Pending sync',
      onPressed: () => Navigator.of(context).push(
        MaterialPageRoute<void>(builder: (_) => const PendingSyncScreen()),
      ),
      icon: Badge(
        isLabelVisible: items.isNotEmpty,
        backgroundColor: conflicts > 0
            ? Theme.of(context).colorScheme.error
            : Theme.of(context).colorScheme.primary,
        label: Text('${items.length}', key: const Key('pending-count')),
        child: Icon(conflicts > 0 ? Icons.sync_problem : Icons.cloud_upload),
      ),
    );
  }
}
