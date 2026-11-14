import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'auth_controller.dart';
import 'auth_models.dart';

/// Shown only when the user has several technician memberships (or none).
class OrgPickerScreen extends ConsumerWidget {
  const OrgPickerScreen({super.key, required this.me});

  final Me me;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final techs = me.technicianMemberships;
    final others = me.memberships.where((m) => !m.isTechnician).toList();
    final auth = ref.read(authControllerProvider.notifier);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Choose organization'),
        actions: [
          TextButton(
            key: const Key('picker-logout'),
            onPressed: auth.logout,
            child: const Text('Sign out'),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('Signed in as ${me.fullName} (${me.email})'),
          const SizedBox(height: 16),
          if (techs.isEmpty)
            const Card(
              key: Key('no-technician-membership'),
              child: ListTile(
                leading: Icon(Icons.lock_outline),
                title: Text('No technician access'),
                subtitle: Text(
                  'This app is for technicians. Your account has no '
                  'technician role in any organization. Use the web app.',
                ),
              ),
            ),
          for (final m in techs)
            Card(
              child: ListTile(
                key: Key('org-${m.organizationId}'),
                leading: const Icon(Icons.business),
                title: Text(m.organizationName),
                subtitle: Text('Technician · ${m.timezone}'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => auth.selectOrg(m.organizationId),
              ),
            ),
          for (final m in others)
            Card(
              child: ListTile(
                enabled: false,
                leading: const Icon(Icons.business_outlined),
                title: Text(m.organizationName),
                subtitle: Text(
                  '${m.role.toLowerCase()} — not available in this app',
                ),
              ),
            ),
        ],
      ),
    );
  }
}
