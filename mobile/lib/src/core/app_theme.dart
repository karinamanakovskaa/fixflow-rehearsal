import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

/// The same colors as the web app (`web/src/app/globals.css`, converted from
/// OKLCH to sRGB) and the same status colors as `web/src/components/
/// StatusBadge.tsx` (Tailwind palette): one brand in both clients, light and
/// dark. Status chips always pair a color with an icon and a text label, so
/// color is never the only signal.
abstract final class Brand {
  // Light (web :root).
  static const primary = Color(0xFF004B97);
  static const foreground = Color(0xFF0F1216);
  static const mutedForeground = Color(0xFF52555B);
  static const muted = Color(0xFFF0F2F5);
  static const border = Color(0xFFDCDEE1);
  static const input = Color(0xFFC2C4C7);
  static const destructive = Color(0xFFC2181D);

  // Dark (web prefers-color-scheme: dark).
  static const primaryDark = Color(0xFF64A1EE);
  static const backgroundDark = Color(0xFF0B0D12);
  static const cardDark = Color(0xFF13161B);
  static const foregroundDark = Color(0xFFF2F2F2);
  static const mutedForegroundDark = Color(0xFFA1A5AB);
  static const mutedDark = Color(0xFF212429);
  static const borderDark = Color(0xFF303338);
  static const inputDark = Color(0xFF45484D);
  static const destructiveDark = Color(0xFFE24942);
}

ThemeData buildAppTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final scheme = dark
      ? const ColorScheme(
          brightness: Brightness.dark,
          primary: Brand.primaryDark,
          onPrimary: Brand.backgroundDark,
          primaryContainer: Color(0xFF1C3A63),
          onPrimaryContainer: Color(0xFFDCE8F8),
          secondary: Color(0xFFB4C3D9),
          onSecondary: Brand.backgroundDark,
          secondaryContainer: Color(0xFF2A3340),
          onSecondaryContainer: Brand.foregroundDark,
          tertiary: Color(0xFFFCD34D),
          onTertiary: Color(0xFF451A03),
          tertiaryContainer: Color(0xFF451A03),
          onTertiaryContainer: Color(0xFFFEF3C7),
          error: Brand.destructiveDark,
          onError: Color(0xFF0B0D12),
          errorContainer: Color(0xFF450A0A),
          onErrorContainer: Color(0xFFFEE2E2),
          surface: Brand.cardDark,
          onSurface: Brand.foregroundDark,
          onSurfaceVariant: Brand.mutedForegroundDark,
          surfaceContainerLowest: Brand.backgroundDark,
          surfaceContainerLow: Color(0xFF181B20),
          surfaceContainer: Color(0xFF1D2025),
          surfaceContainerHigh: Brand.mutedDark,
          surfaceContainerHighest: Color(0xFF2A2D33),
          outline: Brand.inputDark,
          outlineVariant: Brand.borderDark,
          inverseSurface: Brand.foregroundDark,
          onInverseSurface: Brand.backgroundDark,
          inversePrimary: Brand.primary,
        )
      : const ColorScheme(
          brightness: Brightness.light,
          primary: Brand.primary,
          onPrimary: Colors.white,
          primaryContainer: Color(0xFFDCE8F8),
          onPrimaryContainer: Color(0xFF0B2B55),
          secondary: Color(0xFF3D4E66),
          onSecondary: Colors.white,
          secondaryContainer: Color(0xFFE3E9F2),
          onSecondaryContainer: Brand.foreground,
          tertiary: Color(0xFF92400E),
          onTertiary: Colors.white,
          tertiaryContainer: Color(0xFFFFFBEB),
          onTertiaryContainer: Color(0xFF78350F),
          error: Brand.destructive,
          onError: Colors.white,
          errorContainer: Color(0xFFFEF2F2),
          onErrorContainer: Color(0xFF7F1D1D),
          surface: Colors.white,
          onSurface: Brand.foreground,
          onSurfaceVariant: Brand.mutedForeground,
          surfaceContainerLowest: Colors.white,
          surfaceContainerLow: Color(0xFFF7F8FA),
          surfaceContainer: Brand.muted,
          surfaceContainerHigh: Color(0xFFEAECEF),
          surfaceContainerHighest: Color(0xFFE3E5E9),
          outline: Brand.input,
          outlineVariant: Brand.border,
          inverseSurface: Brand.foreground,
          onInverseSurface: Colors.white,
          inversePrimary: Brand.primaryDark,
        );
  final radius = BorderRadius.circular(8);
  return ThemeData(
    colorScheme: scheme,
    // Cards are white (or the dark card color) on a slightly darker page, so
    // every section stands out.
    scaffoldBackgroundColor: dark ? Brand.backgroundDark : Brand.muted,
    appBarTheme: AppBarTheme(
      backgroundColor: scheme.surface,
      foregroundColor: scheme.onSurface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 1,
      shape: Border(bottom: BorderSide(color: scheme.outlineVariant)),
    ),
    cardTheme: CardThemeData(
      color: scheme.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      margin: const EdgeInsets.only(top: 12),
      shape: RoundedRectangleBorder(
        borderRadius: radius,
        side: BorderSide(color: scheme.outlineVariant),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(64, 48),
        shape: RoundedRectangleBorder(borderRadius: radius),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(64, 48),
        shape: RoundedRectangleBorder(borderRadius: radius),
        side: BorderSide(color: scheme.outline),
      ),
    ),
    chipTheme: ChipThemeData(
      shape: RoundedRectangleBorder(
        borderRadius: radius,
        side: BorderSide(color: scheme.outlineVariant),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      border: OutlineInputBorder(borderRadius: radius),
    ),
    dividerTheme: DividerThemeData(color: scheme.outlineVariant),
  );
}

/// Color + icon of a status-like chip.
class ChipStyle {
  const ChipStyle({
    required this.icon,
    required this.background,
    required this.foreground,
    required this.border,
    this.strike = false,
  });

  final IconData icon;
  final Color background;
  final Color foreground;
  final Color border;
  final bool strike;
}

/// Tailwind shades used by the web badges: 50 / 100 / 300 / 900 / 950.
class _Shades {
  const _Shades(this.s50, this.s100, this.s300, this.s900, this.s950);
  final Color s50;
  final Color s100;
  final Color s300;
  final Color s900;
  final Color s950;

  ChipStyle style(IconData icon, bool dark) => ChipStyle(
    icon: icon,
    background: dark ? s950 : s50,
    foreground: dark ? s100 : s900,
    border: s300,
  );
}

const _sky = _Shades(
  Color(0xFFF0F9FF),
  Color(0xFFE0F2FE),
  Color(0xFF7DD3FC),
  Color(0xFF0C4A6E),
  Color(0xFF082F49),
);
const _indigo = _Shades(
  Color(0xFFEEF2FF),
  Color(0xFFE0E7FF),
  Color(0xFFA5B4FC),
  Color(0xFF312E81),
  Color(0xFF1E1B4B),
);
const _violet = _Shades(
  Color(0xFFF5F3FF),
  Color(0xFFEDE9FE),
  Color(0xFFC4B5FD),
  Color(0xFF4C1D95),
  Color(0xFF2E1065),
);
const _amber = _Shades(
  Color(0xFFFFFBEB),
  Color(0xFFFEF3C7),
  Color(0xFFFCD34D),
  Color(0xFF78350F),
  Color(0xFF451A03),
);
const _orange = _Shades(
  Color(0xFFFFF7ED),
  Color(0xFFFFEDD5),
  Color(0xFFFB923C),
  Color(0xFF7C2D12),
  Color(0xFF431407),
);
const _emerald = _Shades(
  Color(0xFFECFDF5),
  Color(0xFFD1FAE5),
  Color(0xFF6EE7B7),
  Color(0xFF064E3B),
  Color(0xFF022C22),
);
const _rose = _Shades(
  Color(0xFFFFF1F2),
  Color(0xFFFFE4E6),
  Color(0xFFFDA4AF),
  Color(0xFF881337),
  Color(0xFF4C0519),
);
const _red = _Shades(
  Color(0xFFFEF2F2),
  Color(0xFFFEE2E2),
  Color(0xFFFCA5A5),
  Color(0xFF7F1D1D),
  Color(0xFF450A0A),
);

ChipStyle _zinc(IconData icon, bool dark, {bool strike = false}) => ChipStyle(
  icon: icon,
  background: dark ? const Color(0xFF27272A) : const Color(0xFFF4F4F5),
  foreground: dark
      ? (strike ? const Color(0xFFE4E4E7) : const Color(0xFFF4F4F5))
      : (strike ? const Color(0xFF3F3F46) : const Color(0xFF27272A)),
  border: const Color(0xFFD4D4D8),
  strike: strike,
);

/// Every request status the server knows; used by tests to check them all.
const allStatuses = [
  'SUBMITTED',
  'TRIAGED',
  'SCHEDULED',
  'ACCEPTED',
  'IN_PROGRESS',
  'BLOCKED',
  'COMPLETED',
  'REOPENED',
  'CLOSED',
  'CANCELED',
];

ChipStyle statusStyle(String status, Brightness brightness) {
  final dark = brightness == Brightness.dark;
  return switch (status) {
    'SUBMITTED' => _sky.style(Icons.radio_button_checked, dark),
    'TRIAGED' => _indigo.style(Icons.search, dark),
    'SCHEDULED' => _violet.style(Icons.event_available, dark),
    'ACCEPTED' => _violet.style(Icons.thumb_up_alt_outlined, dark),
    'IN_PROGRESS' => _amber.style(Icons.construction, dark),
    'BLOCKED' => _orange.style(Icons.pause_circle_outline, dark),
    'COMPLETED' => _emerald.style(Icons.check_circle_outline, dark),
    'REOPENED' => _rose.style(Icons.replay, dark),
    'CLOSED' => _zinc(Icons.lock_outline, dark),
    'CANCELED' => _zinc(Icons.block, dark, strike: true),
    _ => _zinc(Icons.help_outline, dark),
  };
}

ChipStyle priorityStyle(String priority, Brightness brightness) {
  final dark = brightness == Brightness.dark;
  return switch (priority) {
    'HIGH' => _red.style(Icons.warning_amber_rounded, dark),
    'LOW' => _zinc(Icons.south, dark),
    _ => _zinc(Icons.flag_outlined, dark),
  };
}

ChipStyle slaStyle(
  String status,
  Brightness brightness, {
  bool paused = false,
}) {
  final dark = brightness == Brightness.dark;
  if (paused) return _zinc(Icons.pause_circle_outline, dark);
  return switch (status) {
    'OVERDUE' => _red.style(Icons.report_outlined, dark),
    'AT_RISK' => _amber.style(Icons.warning_amber_rounded, dark),
    _ => _emerald.style(Icons.check_circle_outline, dark),
  };
}

/// WCAG 2.x contrast ratio of two opaque colors (1 … 21).
double contrastRatio(Color a, Color b) {
  double channel(double c) =>
      c <= 0.03928 ? c / 12.92 : math.pow((c + 0.055) / 1.055, 2.4).toDouble();
  double luminance(Color c) =>
      0.2126 * channel(c.r) + 0.7152 * channel(c.g) + 0.0722 * channel(c.b);
  final la = luminance(a);
  final lb = luminance(b);
  final hi = math.max(la, lb);
  final lo = math.min(la, lb);
  return (hi + 0.05) / (lo + 0.05);
}

/// A rounded chip with an icon and a text label (the status is never shown
/// by color alone).
class LabelChip extends StatelessWidget {
  const LabelChip({super.key, required this.style, required this.label});

  final ChipStyle style;
  final String label;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: style.background,
      borderRadius: BorderRadius.circular(999),
      border: Border.all(color: style.border),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(style.icon, size: 16, color: style.foreground),
          const SizedBox(width: 6),
          Text(
            label,
            style: TextStyle(
              color: style.foreground,
              fontWeight: FontWeight.w600,
              fontSize: 13,
              decoration: style.strike ? TextDecoration.lineThrough : null,
            ),
          ),
        ],
      ),
    ),
  );
}

/// A visit (assignment) status: SCHEDULED, ACCEPTED, IN_PROGRESS, BLOCKED,
/// COMPLETED, ...
ChipStyle visitStyle(String status, Brightness brightness) {
  final dark = brightness == Brightness.dark;
  return switch (status) {
    'COMPLETED' => _emerald.style(Icons.check_circle_outline, dark),
    'IN_PROGRESS' => _amber.style(Icons.construction, dark),
    'BLOCKED' => _orange.style(Icons.pause_circle_outline, dark),
    'SCHEDULED' => _violet.style(Icons.event_available, dark),
    'ACCEPTED' => _violet.style(Icons.thumb_up_alt_outlined, dark),
    _ => _zinc(Icons.event_busy, dark),
  };
}
