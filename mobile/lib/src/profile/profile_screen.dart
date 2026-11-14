import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../auth/auth_controller.dart';
import '../core/api_client.dart';
import '../core/json.dart';
import '../core/time_format.dart';
import '../core/ui_states.dart';
import '../offline/outbox_controller.dart';
import '../settings/settings_screen.dart';

class WeekDay {
  const WeekDay({
    required this.day,
    required this.windows,
    required this.timeOff,
    required this.visits,
  });

  final String day;
  final List<(DateTime, DateTime)> windows;
  final List<(DateTime, DateTime, String)> timeOff;
  final List<(DateTime, DateTime, String)> visits;
}

/// My availability, time off and visits this week (`GET /schedule`).
/// Read-only: availability is edited by an admin (web).
final myWeekProvider = FutureProvider.autoDispose<List<WeekDay>>((ref) async {
  final api = ref.watch(orgApiProvider);
  final zone = api.session.org.timezone;
  final json = await api.getJson(
    '/schedule',
    query: {'date': localDateParam(DateTime.now(), zone), 'view': 'week'},
  );
  final days = (json['days'] as List?)?.cast<String>() ?? const [];
  final techs = asJsonList(json['technicians']);
  final me = techs.isEmpty ? null : techs.first;
  String dayOf(DateTime t) => localDateParam(t, zone);
  final windows = me == null ? <Json>[] : asJsonList(me['availability']);
  final off = me == null ? <Json>[] : asJsonList(me['time_off']);
  final visits = me == null ? <Json>[] : asJsonList(me['assignments']);
  return [
    for (final d in days)
      WeekDay(
        day: d,
        windows: [
          for (final w in windows)
            if (str(w, 'day') == d) (time(w, 'start_at'), time(w, 'end_at')),
        ],
        timeOff: [
          for (final t in off)
            if (dayOf(time(t, 'start_at')).compareTo(d) <= 0 &&
                dayOf(time(t, 'end_at')).compareTo(d) >= 0)
              (time(t, 'start_at'), time(t, 'end_at'), str(t, 'reason')),
        ],
        visits: [
          for (final v in visits)
            if (dayOf(time(v, 'start_at')) == d)
              (time(v, 'start_at'), time(v, 'end_at'), str(v, 'request_title')),
        ],
      ),
  ];
});

class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key});

  Future<void> _logout(BuildContext context, WidgetRef ref) async {
    final userId = ref.read(apiSessionProvider)?.me.userId;
    final unsent = userId == null
        ? 0
        : await ref.read(outboxStoreProvider).countForUser(userId);
    if (!context.mounted) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Sign out?'),
        content: unsent == 0
            ? null
            : Text(
                '${unsent == 1 ? '1 note or photo is' : '$unsent notes or photos are'} '
                'not on the server yet. They stay '
                'on this phone and are sent after you sign in again. The '
                'saved copy of your jobs is deleted.',
                key: const Key('logout-unsent'),
              ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            key: const Key('confirm-logout'),
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Sign out'),
          ),
        ],
      ),
    );
    if (ok == true) await ref.read(authControllerProvider.notifier).logout();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(apiSessionProvider);
    if (session == null) return const LoadingView();
    final week = ref.watch(myWeekProvider);
    final zone = session.org.timezone;
    final canSwitch = session.me.technicianMemberships.length > 1;
    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(myWeekProvider.future),
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            ListTile(
              leading: const Icon(Icons.person),
              title: Text(session.me.fullName, key: const Key('profile-name')),
              subtitle: Text(session.me.email),
            ),
            ListTile(
              leading: const Icon(Icons.business),
              title: Text(session.org.organizationName),
              subtitle: Text('Technician · times in $zone'),
            ),
            if (canSwitch)
              ListTile(
                key: const Key('switch-org'),
                leading: const Icon(Icons.swap_horiz),
                title: const Text('Switch organization'),
                onTap: () =>
                    ref.read(authControllerProvider.notifier).clearOrg(),
              ),
            ListTile(
              key: const Key('open-settings'),
              leading: const Icon(Icons.settings),
              title: const Text('API settings'),
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const SettingsScreen()),
              ),
            ),
            ListTile(
              key: const Key('logout'),
              leading: const Icon(Icons.logout),
              title: const Text('Sign out'),
              onTap: () => _logout(context, ref),
            ),
            const Divider(),
            Text('My week', style: Theme.of(context).textTheme.titleMedium),
            const Text(
              'Working hours are set by your administrator.',
              style: TextStyle(fontSize: 12),
            ),
            const SizedBox(height: 8),
            week.when(
              loading: () => const Padding(
                padding: EdgeInsets.all(16),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (e, _) => SizedBox(
                height: 220,
                child: FailureView(
                  error: e,
                  onRetry: () => ref.invalidate(myWeekProvider),
                ),
              ),
              data: (days) => Column(
                key: const Key('my-week'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [for (final d in days) _DayRow(day: d, zone: zone)],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _DayRow extends StatelessWidget {
  const _DayRow({required this.day, required this.zone});

  final WeekDay day;
  final String zone;

  @override
  Widget build(BuildContext context) {
    final hours = day.windows.isEmpty
        ? 'Not available'
        : day.windows
              .map(
                (w) => '${formatClock(w.$1, zone)}–${formatClock(w.$2, zone)}',
              )
              .join(', ');
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '${day.day}: $hours',
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          for (final t in day.timeOff)
            Text('  Time off${t.$3.isEmpty ? '' : ': ${t.$3}'}'),
          for (final v in day.visits)
            Text(
              '  ${formatClock(v.$1, zone)}–${formatClock(v.$2, zone)} ${v.$3}',
            ),
        ],
      ),
    );
  }
}
