import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'api_settings.dart';

class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({super.key});

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _controller = TextEditingController(
    text: ref.read(apiBaseUrlProvider),
  );

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    final saved = await ref
        .read(apiBaseUrlProvider.notifier)
        .save(_controller.text);
    if (saved && mounted) Navigator.of(context).pop();
  }

  Future<void> _reset() async {
    await ref.read(apiBaseUrlProvider.notifier).reset();
    _controller.text = defaultApiBaseUrl;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('API settings')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextFormField(
              key: const Key('api-url-field'),
              controller: _controller,
              keyboardType: TextInputType.url,
              autocorrect: false,
              decoration: const InputDecoration(
                labelText: 'API base URL',
                helperText:
                    'Emulator: http://10.0.2.2:8000 · USB phone with '
                    'adb reverse: http://localhost:8000',
                helperMaxLines: 2,
                border: OutlineInputBorder(),
              ),
              validator: (value) => normalizeApiBaseUrl(value ?? '') == null
                  ? 'Enter an http:// or https:// URL, e.g. http://10.0.2.2:8000'
                  : null,
            ),
            const SizedBox(height: 8),
            Text(
              'Build default: $defaultApiBaseUrl',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 16),
            FilledButton(
              key: const Key('save-api-url'),
              onPressed: _save,
              child: const Text('Save'),
            ),
            TextButton(
              key: const Key('reset-api-url'),
              onPressed: _reset,
              child: const Text('Reset to default'),
            ),
          ],
        ),
      ),
    );
  }
}
