import 'package:material_ui/material_ui.dart';

import 'home/home_screen.dart';

class FixFlowApp extends StatelessWidget {
  const FixFlowApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'FixFlow Technician',
      theme: ThemeData(colorSchemeSeed: const Color(0xFF1F6FEB)),
      home: const HomeScreen(),
    );
  }
}
