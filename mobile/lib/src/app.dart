import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'auth/auth_controller.dart';
import 'auth/auth_models.dart';
import 'auth/login_screen.dart';
import 'auth/org_picker_screen.dart';
import 'core/app_theme.dart';
import 'core/ui_states.dart';
import 'home/home_screen.dart';

class FixFlowApp extends ConsumerStatefulWidget {
  const FixFlowApp({super.key});

  @override
  ConsumerState<FixFlowApp> createState() => _FixFlowAppState();
}

class _FixFlowAppState extends ConsumerState<FixFlowApp> {
  final _navigatorKey = GlobalKey<NavigatorState>();

  @override
  Widget build(BuildContext context) {
    // Sign-out, session expiry or an org switch: close every open screen so
    // nothing of the previous session/organization stays visible.
    ref.listen(authControllerProvider, (previous, next) {
      final sameOrg =
          previous is SignedIn &&
          next is SignedIn &&
          previous.org?.organizationId == next.org?.organizationId;
      if (!sameOrg) {
        _navigatorKey.currentState?.popUntil((route) => route.isFirst);
      }
    });
    final auth = ref.watch(authControllerProvider);
    return MaterialApp(
      title: 'FixFlow Technician',
      navigatorKey: _navigatorKey,
      // The web app's colors, light and dark (follows the phone setting).
      theme: buildAppTheme(Brightness.light),
      darkTheme: buildAppTheme(Brightness.dark),
      themeMode: ThemeMode.system,
      home: switch (auth) {
        AuthRestoring() => const Scaffold(
          body: LoadingView(label: 'Signing in…'),
        ),
        AuthRestoreFailed(:final message) => Scaffold(
          appBar: AppBar(title: const Text('FixFlow Technician')),
          body: MessageView(
            key: const Key('restore-failed'),
            icon: Icons.cloud_off,
            title: 'Cannot reach the server',
            message: message,
            action: ref.read(authControllerProvider.notifier).restore,
          ),
          bottomNavigationBar: SafeArea(
            child: TextButton(
              key: const Key('restore-logout'),
              onPressed: ref.read(authControllerProvider.notifier).logout,
              child: const Text('Sign out'),
            ),
          ),
        ),
        SignedOut(:final notice) => LoginScreen(notice: notice),
        SignedIn(org: null, :final me) => OrgPickerScreen(me: me),
        SignedIn(:final org) => HomeShell(key: ValueKey(org!.organizationId)),
      },
    );
  }
}
