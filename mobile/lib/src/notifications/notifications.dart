import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';
import '../core/json.dart';

class AppNotification {
  const AppNotification({
    required this.id,
    required this.type,
    required this.title,
    required this.requestId,
    required this.createdAt,
    required this.readAt,
  });

  factory AppNotification.fromJson(Json json) => AppNotification(
    id: str(json, 'id'),
    type: str(json, 'type'),
    title: str(json, 'title'),
    requestId: strOrNull(json, 'request_id'),
    createdAt: time(json, 'created_at'),
    readAt: timeOrNull(json, 'read_at'),
  );

  final String id;
  final String type;
  final String title;
  final String? requestId;
  final DateTime createdAt;
  final DateTime? readAt;

  bool get isUnread => readAt == null;
}

class NotificationsPage {
  const NotificationsPage({
    required this.items,
    required this.total,
    required this.unreadCount,
  });

  final List<AppNotification> items;
  final int total;
  final int unreadCount;
}

/// Notifications of the signed-in user in the selected org (the server
/// scopes them to recipient + organization).
class NotificationsRepository {
  NotificationsRepository(this._api);

  final OrgApi _api;

  Future<NotificationsPage> list({int limit = 50}) async {
    final json = await _api.getJson('/notifications', query: {'limit': limit});
    return NotificationsPage(
      items: asJsonList(json['items']).map(AppNotification.fromJson).toList(),
      total: integer(json, 'total'),
      unreadCount: integer(json, 'unread_count'),
    );
  }

  Future<void> markRead(String id) => _api.postJson('/notifications/$id/read');

  Future<void> markAllRead() => _api.postJson('/notifications/read-all');
}

final notificationsRepositoryProvider = Provider<NotificationsRepository>(
  (ref) => NotificationsRepository(ref.watch(orgApiProvider)),
);

final notificationsProvider = FutureProvider<NotificationsPage>(
  (ref) => ref.watch(notificationsRepositoryProvider).list(),
);
