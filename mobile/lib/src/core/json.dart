/// Small, strict helpers for reading API JSON. A missing required field
/// throws [FormatException], which the repositories turn into an error state
/// instead of showing half-parsed data.
library;

typedef Json = Map<String, Object?>;

Json asJson(Object? value) {
  if (value is Map) return value.cast<String, Object?>();
  throw FormatException('Expected a JSON object, got ${value.runtimeType}');
}

Json? asJsonOrNull(Object? value) => value == null ? null : asJson(value);

List<Json> asJsonList(Object? value) {
  if (value == null) return const [];
  if (value is List) return value.map(asJson).toList();
  throw FormatException('Expected a JSON list, got ${value.runtimeType}');
}

String str(Json json, String key) {
  final v = json[key];
  if (v is String) return v;
  throw FormatException('Field "$key" must be a string');
}

String? strOrNull(Json json, String key) {
  final v = json[key];
  return v is String ? v : null;
}

int integer(Json json, String key) {
  final v = json[key];
  if (v is int) return v;
  throw FormatException('Field "$key" must be an integer');
}

int? intOrNull(Json json, String key) {
  final v = json[key];
  return v is int ? v : null;
}

bool boolean(Json json, String key, {bool fallback = false}) {
  final v = json[key];
  return v is bool ? v : fallback;
}

/// API times are ISO 8601 with an offset; they are kept as UTC instants.
DateTime time(Json json, String key) {
  final v = json[key];
  if (v is String) return DateTime.parse(v).toUtc();
  throw FormatException('Field "$key" must be a timestamp');
}

DateTime? timeOrNull(Json json, String key) {
  final v = json[key];
  return v is String ? DateTime.parse(v).toUtc() : null;
}

/// `{items, total, limit, offset}` (API pagination).
class Paged<T> {
  const Paged({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
    this.cachedAt,
  });

  factory Paged.fromJson(
    Json json,
    T Function(Json) item, {
    DateTime? cachedAt,
  }) => Paged(
    items: asJsonList(json['items']).map(item).toList(),
    total: integer(json, 'total'),
    limit: integer(json, 'limit'),
    offset: integer(json, 'offset'),
    cachedAt: cachedAt,
  );

  final List<T> items;
  final int total;
  final int limit;
  final int offset;

  /// Null: fresh from the server. Otherwise read from the phone's cache
  /// (no network), last synced at this time.
  final DateTime? cachedAt;

  bool get hasMore => offset + items.length < total;
}
