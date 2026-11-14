import 'package:material_ui/material_ui.dart';

import 'api_error.dart';

/// Explicit screen states (MOB-03). Every list/detail screen uses these, so
/// loading, empty, error, no access and session expiry always look the same.

class LoadingView extends StatelessWidget {
  const LoadingView({super.key, this.label = 'Loading…'});

  final String label;

  @override
  Widget build(BuildContext context) => Center(
    key: const Key('state-loading'),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const CircularProgressIndicator(),
        const SizedBox(height: 12),
        Text(label),
      ],
    ),
  );
}

class MessageView extends StatelessWidget {
  const MessageView({
    super.key,
    required this.icon,
    required this.title,
    this.message,
    this.action,
    this.actionLabel,
  });

  final IconData icon;
  final String title;
  final String? message;
  final VoidCallback? action;
  final String? actionLabel;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    // Scrollable, so pull-to-refresh also works on an empty/error screen.
    return LayoutBuilder(
      builder: (context, constraints) => SingleChildScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: constraints.maxHeight),
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(icon, size: 48, color: theme.colorScheme.outline),
                  const SizedBox(height: 12),
                  Text(
                    title,
                    style: theme.textTheme.titleMedium,
                    textAlign: TextAlign.center,
                  ),
                  if (message != null) ...[
                    const SizedBox(height: 8),
                    Text(message!, textAlign: TextAlign.center),
                  ],
                  if (action != null) ...[
                    const SizedBox(height: 16),
                    FilledButton.tonal(
                      key: const Key('state-action'),
                      onPressed: action,
                      child: Text(actionLabel ?? 'Try again'),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class EmptyView extends StatelessWidget {
  const EmptyView({super.key, required this.title, this.message});

  final String title;
  final String? message;

  @override
  Widget build(BuildContext context) => MessageView(
    key: const Key('state-empty'),
    icon: Icons.inbox_outlined,
    title: title,
    message: message,
  );
}

/// Picks the right state for an error from a provider.
class FailureView extends StatelessWidget {
  const FailureView({super.key, required this.error, this.onRetry});

  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final failure = ApiFailure.from(error);
    final requestId = failure.requestId == null
        ? ''
        : '\nRequest ID: ${failure.requestId}';
    return switch (failure.kind) {
      FailureKind.forbidden => MessageView(
        key: const Key('state-forbidden'),
        icon: Icons.lock_outline,
        title: 'No access',
        message: failure.userMessage,
      ),
      FailureKind.notFound => MessageView(
        key: const Key('state-not-found'),
        icon: Icons.search_off,
        title: 'Not available',
        message: failure.userMessage,
        action: onRetry,
        actionLabel: 'Reload',
      ),
      FailureKind.unauthorized => MessageView(
        key: const Key('state-session-expired'),
        icon: Icons.timer_off_outlined,
        title: 'Session expired',
        message: failure.userMessage,
      ),
      _ => MessageView(
        key: const Key('state-error'),
        icon: Icons.error_outline,
        title: 'Could not load',
        message: '${failure.userMessage}$requestId',
        action: onRetry,
      ),
    };
  }
}

/// A failed action: a dialog, so the user cannot miss it.
Future<void> showFailureDialog(
  BuildContext context,
  Object error, {
  String title = 'Not done',
}) {
  final failure = ApiFailure.from(error);
  return showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      key: const Key('failure-dialog'),
      title: Text(title),
      content: Text(
        failure.requestId == null
            ? failure.userMessage
            : '${failure.userMessage}\n\nRequest ID: ${failure.requestId}',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('OK'),
        ),
      ],
    ),
  );
}

/// For a command that kept its client id: offers "Retry" (the same id is
/// sent again, so the server stores it only once). Returns true for retry.
Future<bool> askRetry(BuildContext context, Object error) async {
  final failure = ApiFailure.from(error);
  if (!failure.isRetryable) {
    await showFailureDialog(context, failure);
    return false;
  }
  final retry = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      key: const Key('retry-dialog'),
      title: const Text('Not sent'),
      content: Text('${failure.userMessage}\n\nNothing was saved yet.'),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const Key('retry-button'),
          onPressed: () => Navigator.of(context).pop(true),
          child: const Text('Retry'),
        ),
      ],
    ),
  );
  return retry ?? false;
}

void showSuccess(BuildContext context, String text) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(text)));
}
