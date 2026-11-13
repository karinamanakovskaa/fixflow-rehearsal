import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../api/health.dart';
import '../settings/api_settings.dart';
import '../settings/settings_screen.dart';

class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final baseUrl = ref.watch(apiBaseUrlProvider);
    final readiness = ref.watch(apiReadinessProvider);
    final checking = readiness.isLoading;

    final (
      IconData icon,
      Color color,
      String title,
      String detail,
    ) = switch (readiness) {
      _ when checking => (Icons.sync, Colors.grey, 'Checking API…', baseUrl),
      AsyncData(value: ApiReady()) => (
        Icons.check_circle,
        Colors.green,
        'API ready',
        baseUrl,
      ),
      AsyncData(value: ApiNotReady(:final reason)) => (
        Icons.error,
        Colors.red,
        'API not ready',
        reason,
      ),
      AsyncError(:final error) => (
        Icons.error,
        Colors.red,
        'API not ready',
        '$error',
      ),
      _ => (Icons.sync, Colors.grey, 'Checking API…', baseUrl),
    };

    return Scaffold(
      appBar: AppBar(
        title: const Text('FixFlow Technician'),
        actions: [
          IconButton(
            key: const Key('open-settings'),
            tooltip: 'API settings',
            icon: const Icon(Icons.settings),
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute<void>(builder: (_) => const SettingsScreen()),
            ),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: ListTile(
              key: const Key('api-status'),
              leading: checking
                  ? const SizedBox.square(
                      dimension: 24,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : Icon(icon, color: color),
              title: Text(title),
              subtitle: Text(detail),
            ),
          ),
          const SizedBox(height: 8),
          Text('API: $baseUrl', style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 16),
          FilledButton.icon(
            key: const Key('check-again'),
            onPressed: checking
                ? null
                : () => ref.invalidate(apiReadinessProvider),
            icon: const Icon(Icons.refresh),
            label: const Text('Check again'),
          ),
        ],
      ),
    );
  }
}
