import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../api/health.dart';
import '../core/api_error.dart';
import '../settings/api_settings.dart';
import '../settings/settings_screen.dart';
import 'auth_controller.dart';

class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key, this.notice});

  /// e.g. "Your session has expired. Sign in again."
  final String? notice;

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _formKey = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _sending = false;
  bool _showPassword = false;
  String? _error;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await ref
          .read(authControllerProvider.notifier)
          .login(_email.text.trim(), _password.text);
    } on ApiFailure catch (e) {
      if (mounted) setState(() => _error = e.userMessage);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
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
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (widget.notice != null)
              Card(
                key: const Key('login-notice'),
                color: theme.colorScheme.secondaryContainer,
                child: ListTile(
                  leading: const Icon(Icons.info_outline),
                  title: Text(widget.notice!),
                ),
              ),
            const ApiStatusCard(),
            const SizedBox(height: 16),
            TextFormField(
              key: const Key('login-email'),
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              autofillHints: const [AutofillHints.email],
              decoration: const InputDecoration(
                labelText: 'Email',
                border: OutlineInputBorder(),
              ),
              validator: (v) =>
                  (v ?? '').trim().contains('@') ? null : 'Enter your email',
            ),
            const SizedBox(height: 12),
            TextFormField(
              key: const Key('login-password'),
              controller: _password,
              obscureText: !_showPassword,
              autofillHints: const [AutofillHints.password],
              decoration: InputDecoration(
                labelText: 'Password',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  key: const Key('login-password-toggle'),
                  // The tooltip is also the accessible name (TalkBack).
                  tooltip: _showPassword ? 'Hide password' : 'Show password',
                  isSelected: _showPassword,
                  icon: Icon(
                    _showPassword
                        ? Icons.visibility_off_outlined
                        : Icons.visibility_outlined,
                  ),
                  onPressed: () =>
                      setState(() => _showPassword = !_showPassword),
                ),
              ),
              validator: (v) =>
                  (v ?? '').isEmpty ? 'Enter your password' : null,
              onFieldSubmitted: (_) => _sending ? null : _submit(),
            ),
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(
                _error!,
                key: const Key('login-error'),
                style: TextStyle(color: theme.colorScheme.error),
              ),
            ],
            const SizedBox(height: 16),
            FilledButton(
              key: const Key('login-submit'),
              onPressed: _sending ? null : _submit,
              child: Text(_sending ? 'Signing in…' : 'Sign in'),
            ),
          ],
        ),
      ),
    );
  }
}

/// Shows whether the API at the configured address is reachable.
class ApiStatusCard extends ConsumerWidget {
  const ApiStatusCard({super.key});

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
    return Card(
      child: Column(
        children: [
          ListTile(
            key: const Key('api-status'),
            leading: checking
                ? const SizedBox.square(
                    dimension: 24,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : Icon(icon, color: color),
            title: Text(title),
            subtitle: Text(detail),
            trailing: IconButton(
              key: const Key('check-again'),
              tooltip: 'Check again',
              icon: const Icon(Icons.refresh),
              onPressed: checking
                  ? null
                  : () => ref.invalidate(apiReadinessProvider),
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(
              'API: $baseUrl',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
        ],
      ),
    );
  }
}
