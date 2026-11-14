import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/time_format.dart';
import '../core/ui_states.dart';
import '../jobs/job_detail_screen.dart';
import 'notifications.dart';

class NotificationsScreen extends ConsumerWidget {
  const NotificationsScreen({super.key});

  Future<void> _open(
    BuildContext context,
    WidgetRef ref,
    AppNotification n,
  ) async {
    if (n.isUnread) {
      try {
        await ref.read(notificationsRepositoryProvider).markRead(n.id);
        ref.invalidate(notificationsProvider);
      } on Exception catch (e) {
        if (context.mounted) await showFailureDialog(context, e);
        return;
      }
    }
    if (n.requestId != null && context.mounted) {
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => JobDetailScreen(id: n.requestId!),
        ),
      );
    }
  }

  Future<void> _markAll(BuildContext context, WidgetRef ref) async {
    try {
      await ref.read(notificationsRepositoryProvider).markAllRead();
      ref.invalidate(notificationsProvider);
    } on Exception catch (e) {
      if (context.mounted) await showFailureDialog(context, e);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final page = ref.watch(notificationsProvider);
    final zone = ref.watch(apiSessionProvider)?.org.timezone ?? 'Asia/Bishkek';
    final unread = page.value?.unreadCount ?? 0;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          if (unread > 0)
            TextButton(
              key: const Key('mark-all-read'),
              onPressed: () => _markAll(context, ref),
              child: const Text('Mark all read'),
            ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(notificationsProvider.future),
        child: page.when(
          loading: () => const LoadingView(),
          error: (e, _) => FailureView(
            error: e,
            onRetry: () => ref.invalidate(notificationsProvider),
          ),
          data: (p) => p.items.isEmpty
              ? const EmptyView(title: 'No notifications')
              : ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  children: [
                    for (final n in p.items)
                      ListTile(
                        key: Key('notification-${n.id}'),
                        leading: Icon(
                          n.isUnread
                              ? Icons.circle
                              : Icons.check_circle_outline,
                          size: n.isUnread ? 12 : 20,
                          color: n.isUnread
                              ? Theme.of(context).colorScheme.primary
                              : null,
                        ),
                        title: Text(
                          n.title,
                          style: n.isUnread
                              ? const TextStyle(fontWeight: FontWeight.bold)
                              : null,
                        ),
                        subtitle: Text(formatDateTime(n.createdAt, zone)),
                        onTap: () => _open(context, ref, n),
                      ),
                  ],
                ),
        ),
      ),
    );
  }
}
