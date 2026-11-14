/// Fictional API payloads in the server's shape (see docs/API.md).
library;

const orgA = '11111111-1111-1111-1111-111111111111';
const orgB = '22222222-2222-2222-2222-222222222222';
const jobId = '33333333-3333-3333-3333-333333333333';
const itemId = '44444444-4444-4444-4444-444444444444';
const testToken = 'test-token-not-real';

Map<String, Object?> membership(
  String orgId,
  String name, {
  String role = 'TECHNICIAN',
}) => {
  'membership_id': 'm-$orgId',
  'organization_id': orgId,
  'organization_name': name,
  'organization_slug': name.toLowerCase(),
  'timezone': 'Asia/Bishkek',
  'role': role,
};

Map<String, Object?> meJson({List<Map<String, Object?>>? memberships}) => {
  'user': {
    'id': 'u-tech',
    'email': 'tech.a@demo.fixflow.local',
    'full_name': 'Timur Technician',
  },
  'memberships': memberships ?? [membership(orgA, 'Ala-Too Service')],
  'session': {'client': 'mobile', 'expires_at': '2026-11-15T06:00:00Z'},
};

Map<String, Object?> page(List<Object?> items, {int? total}) => {
  'items': items,
  'total': total ?? items.length,
  'limit': 20,
  'offset': 0,
};

Map<String, Object?> jobSummary({
  String id = jobId,
  String title = 'Server room AC drips water',
  String status = 'IN_PROGRESS',
}) => {
  'id': id,
  'title': title,
  'status': status,
  'priority': 'HIGH',
  'category': {'id': 'c1', 'name': 'HVAC'},
  'property': {'id': 'p1', 'name': 'Main office', 'address': '12 Chui Ave'},
  'asset': {
    'id': 'a1',
    'code': 'AC-02',
    'name': 'Server room AC',
    'asset_type': 'AC',
    'status': 'ACTIVE',
  },
  'technician_name': 'Timur Technician',
  'duplicate_of_id': null,
  'sla_status': 'ON_TRACK',
  'sla_due_at': '2026-11-16T06:00:00Z',
  'created_at': '2026-11-14T03:00:00Z',
  'updated_at': '2026-11-14T04:00:00Z',
};

Map<String, Object?> transition(
  String to, {
  bool reason = false,
  bool note = false,
  bool photo = false,
}) => {
  'action': 'transition',
  'to_status': to,
  'reason_required': reason,
  'note_required': note,
  'photo_required': photo,
};

Map<String, Object?> action(String name) => {
  'action': name,
  'to_status': null,
  'reason_required': false,
  'note_required': false,
  'photo_required': false,
};

Map<String, Object?> jobDetail({
  String status = 'IN_PROGRESS',
  List<Map<String, Object?>>? allowed,
  bool hasPhoto = false,
}) => {
  'id': jobId,
  'organization': {'id': orgA, 'name': 'Ala-Too Service'},
  'author': {'id': 'u-cust', 'name': 'Aigerim Customer'},
  'customer_membership_id': 'm-cust',
  'title': 'Server room AC drips water',
  'description': 'Water on the floor under the unit.',
  'status': status,
  'priority': 'HIGH',
  'category': {'id': 'c1', 'name': 'HVAC'},
  'property': {
    'id': 'p1',
    'name': 'Main office',
    'address': '12 Chui Ave',
    'access_instructions': 'Ask the guard for the key',
  },
  'asset': {
    'id': 'a1',
    'code': 'AC-02',
    'name': 'Server room AC',
    'asset_type': 'AC',
    'status': 'ACTIVE',
  },
  'preferred_start_at': null,
  'preferred_end_at': null,
  'duplicate_of': null,
  'current_assignment': {
    'id': 'as1',
    'technician_id': 't1',
    'technician_name': 'Timur Technician',
    // 10:00–12:00 in Asia/Bishkek (UTC+6).
    'start_at': '2026-11-16T04:00:00Z',
    'end_at': '2026-11-16T06:00:00Z',
    'status': status,
    'has_completion_photo': hasPhoto,
  },
  'completed_at': null,
  'closed_at': null,
  'created_at': '2026-11-14T03:00:00Z',
  'updated_at': '2026-11-14T04:00:00Z',
  'estimate': null,
  'sla': {
    'status': 'ON_TRACK',
    'final': false,
    'priority': 'HIGH',
    'budget_seconds': 28800,
    'used_seconds': 7200,
    'remaining_seconds': 21600,
    'due_at': '2026-11-16T06:00:00Z',
    'at_risk_at': null,
    'paused': false,
    'paused_since': null,
    'stopped_at': null,
    'escalated_at': null,
    'timezone': 'Asia/Bishkek',
    'events': <Object?>[],
  },
  'materials': <Object?>[],
  'attachments': <Object?>[],
  'feedback': null,
  'allowed_actions':
      allowed ??
      [
        transition('BLOCKED', reason: true),
        transition('COMPLETED', note: true, photo: true),
        action('add_note'),
        action('use_material'),
      ],
  'timeline': [
    {
      'at': '2026-11-14T03:00:00Z',
      'kind': 'STATUS_CHANGED',
      'actor_name': 'Dina Dispatcher',
      'summary': 'Scheduled',
      'details': <String, Object?>{},
    },
  ],
};

Map<String, Object?> estimate({int version = 1, String status = 'APPROVED'}) =>
    {
      'id': 'e$version',
      'request_id': jobId,
      'version': version,
      'status': status,
      'supersedes_id': null,
      'labor_minutes': 60,
      'labor_rate_tyiyn_per_hour': 100000,
      'labor_total_tyiyn': 100000,
      'materials_total_tyiyn': 50000,
      'total_tyiyn': 150000,
      'currency': 'KGS',
      'labor_rate_display': '1 000.00 KGS',
      'labor_total_display': '1 000.00 KGS',
      'materials_total_display': '500.00 KGS',
      'total_display': '1 500.00 KGS',
      'lines': [
        {
          'id': 'l1',
          'inventory_item_id': itemId,
          'description': 'HVAC filter',
          'quantity': 2,
          'unit_price_tyiyn': 25000,
          'line_total_tyiyn': 50000,
          'unit_price_display': '250.00 KGS',
          'line_total_display': '500.00 KGS',
        },
      ],
      'created_by_name': 'Dina Dispatcher',
      'created_at': '2026-11-14T03:00:00Z',
      'submitted_at': '2026-11-14T03:10:00Z',
      'decided_by_user_id': null,
      'decided_by_name': null,
      'decided_at': null,
    };

Map<String, Object?> stockItem({int onHand = 3}) => {
  'id': itemId,
  'code': 'HV-FILTER',
  'name': 'HVAC filter',
  'unit': 'pcs',
  'on_hand': onHand,
  'reorder_threshold': 2,
  'is_low_stock': false,
  'unit_price_tyiyn': 25000,
  'unit_price_display': '250.00 KGS',
  'is_active': true,
  'updated_at': '2026-11-14T03:00:00Z',
};

Map<String, Object?> notification({
  String id = 'n1',
  bool read = false,
  String? requestId = jobId,
}) => {
  'id': id,
  'type': 'assignment.created',
  'title': 'New visit: Server room AC drips water',
  'request_id': requestId,
  'payload': <String, Object?>{},
  'created_at': '2026-11-14T03:00:00Z',
  'read_at': read ? '2026-11-14T03:05:00Z' : null,
};

Map<String, Object?> schedule() => {
  'view': 'week',
  'timezone': 'Asia/Bishkek',
  'days': ['2026-11-16', '2026-11-17'],
  'start_at': '2026-11-15T18:00:00Z',
  'end_at': '2026-11-17T18:00:00Z',
  'technicians': [
    {
      'technician_id': 't1',
      'full_name': 'Timur Technician',
      'is_active': true,
      'availability': [
        {
          'day': '2026-11-16',
          'start_at': '2026-11-16T03:00:00Z',
          'end_at': '2026-11-16T12:00:00Z',
        },
      ],
      'time_off': [
        {
          'id': 'to1',
          'technician_id': 't1',
          'start_at': '2026-11-17T03:00:00Z',
          'end_at': '2026-11-17T12:00:00Z',
          'reason': 'Training',
        },
      ],
      'assignments': [
        {
          'id': 'as1',
          'request_id': jobId,
          'request_title': 'Server room AC drips water',
          'request_status': 'IN_PROGRESS',
          'status': 'IN_PROGRESS',
          'is_active': true,
          'start_at': '2026-11-16T04:00:00Z',
          'end_at': '2026-11-16T06:00:00Z',
          'timezone': 'Asia/Bishkek',
          'conflicts': <String>[],
        },
      ],
      'has_conflicts': false,
    },
  ],
};
