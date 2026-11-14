import 'package:intl/intl.dart';
import 'package:timezone/data/latest_10y.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

var _initialized = false;

/// Loads the IANA time zone database once (main() and tests call it).
void initTimeZones() {
  if (_initialized) return;
  tzdata.initializeTimeZones();
  _initialized = true;
}

tz.Location _location(String name) {
  initTimeZones();
  try {
    return tz.getLocation(name);
  } on tz.LocationNotFoundException {
    return tz.UTC;
  }
}

/// [instant] (UTC) as wall-clock time in the org time zone [zone].
tz.TZDateTime inZone(DateTime instant, String zone) =>
    tz.TZDateTime.from(instant, _location(zone));

/// e.g. "Mon 16 Nov, 10:00".
String formatDateTime(DateTime instant, String zone) =>
    DateFormat('EEE d MMM, HH:mm').format(inZone(instant, zone));

/// e.g. "Mon 16 Nov".
String formatDay(DateTime instant, String zone) =>
    DateFormat('EEE d MMM').format(inZone(instant, zone));

/// e.g. "10:00".
String formatClock(DateTime instant, String zone) =>
    DateFormat('HH:mm').format(inZone(instant, zone));

/// e.g. "Mon 16 Nov, 10:00–12:00" (or both dates when it spans days).
String formatRange(DateTime start, DateTime end, String zone) {
  final s = inZone(start, zone);
  final e = inZone(end, zone);
  final sameDay = s.year == e.year && s.month == e.month && s.day == e.day;
  return sameDay
      ? '${formatDateTime(start, zone)}–${formatClock(end, zone)}'
      : '${formatDateTime(start, zone)} – ${formatDateTime(end, zone)}';
}

/// Today's local date in [zone] as `YYYY-MM-DD` (the `/schedule` parameter).
String localDateParam(DateTime now, String zone) =>
    DateFormat('yyyy-MM-dd').format(inZone(now, zone));

/// Working time, e.g. "5 h 20 min", "45 min".
String formatDuration(int seconds) {
  final minutes = (seconds.abs() / 60).floor();
  final h = minutes ~/ 60;
  final m = minutes % 60;
  if (h == 0) return '$m min';
  if (m == 0) return '$h h';
  return '$h h $m min';
}
