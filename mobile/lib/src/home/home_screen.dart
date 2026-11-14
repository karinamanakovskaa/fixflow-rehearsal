import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../jobs/jobs_list_screen.dart';
import '../notifications/notifications.dart';
import '../offline/offline_widgets.dart';
import '../offline/outbox_controller.dart';
import '../notifications/notifications_screen.dart';
import '../profile/profile_screen.dart';

/// Signed in, organization chosen: Jobs · Notifications · Profile.
class HomeShell extends ConsumerStatefulWidget {
  const HomeShell({super.key});

  @override
  ConsumerState<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends ConsumerState<HomeShell> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    final unread = ref.watch(notificationsProvider).value?.unreadCount ?? 0;
    // Keeps the outbox alive while signed in: it sends what waits on start
    // and whenever the connection comes back (MOB-06).
    ref.watch(outboxProvider);
    return Scaffold(
      body: Column(
        children: [
          Expanded(
            child: IndexedStack(
              index: _tab,
              children: const [
                JobsListScreen(),
                NotificationsScreen(),
                ProfileScreen(),
              ],
            ),
          ),
          const OfflineBanner(),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) {
          // Fresh server state whenever a tab is opened.
          if (i == 1) ref.invalidate(notificationsProvider);
          setState(() => _tab = i);
        },
        destinations: [
          const NavigationDestination(
            key: Key('tab-jobs'),
            icon: Icon(Icons.assignment_outlined),
            label: 'Jobs',
          ),
          NavigationDestination(
            key: const Key('tab-notifications'),
            icon: Badge(
              isLabelVisible: unread > 0,
              label: Text('$unread', key: const Key('unread-badge')),
              child: const Icon(Icons.notifications_outlined),
            ),
            label: 'Notifications',
          ),
          const NavigationDestination(
            key: Key('tab-profile'),
            icon: Icon(Icons.person_outline),
            label: 'Profile',
          ),
        ],
      ),
    );
  }
}
