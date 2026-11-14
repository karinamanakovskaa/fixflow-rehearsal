import 'dart:typed_data';

import '../core/json.dart';

/// Request statuses that mean "my work is still open".
const activeStatuses = ['SCHEDULED', 'ACCEPTED', 'IN_PROGRESS', 'BLOCKED'];
const doneStatuses = ['COMPLETED', 'CLOSED'];

String statusLabel(String status) => switch (status) {
  'SUBMITTED' => 'Submitted',
  'TRIAGED' => 'Triaged',
  'SCHEDULED' => 'Scheduled',
  'ACCEPTED' => 'Accepted',
  'IN_PROGRESS' => 'In progress',
  'BLOCKED' => 'Blocked',
  'COMPLETED' => 'Completed',
  'REOPENED' => 'Reopened',
  'CLOSED' => 'Closed',
  'CANCELED' => 'Canceled',
  _ => status,
};

String priorityLabel(String priority) => switch (priority) {
  'HIGH' => 'High',
  'NORMAL' => 'Normal',
  'LOW' => 'Low',
  _ => priority,
};

String slaLabel(String status) => switch (status) {
  'ON_TRACK' => 'On track',
  'AT_RISK' => 'At risk',
  'OVERDUE' => 'Overdue',
  _ => status,
};

class JobSummary {
  const JobSummary({
    required this.id,
    required this.title,
    required this.status,
    required this.priority,
    required this.categoryName,
    required this.propertyName,
    required this.address,
    required this.assetName,
    required this.slaStatus,
    required this.slaDueAt,
    required this.updatedAt,
  });

  factory JobSummary.fromJson(Json json) {
    final property = asJson(json['property']);
    final asset = asJsonOrNull(json['asset']);
    return JobSummary(
      id: str(json, 'id'),
      title: str(json, 'title'),
      status: str(json, 'status'),
      priority: str(json, 'priority'),
      categoryName: str(asJson(json['category']), 'name'),
      propertyName: str(property, 'name'),
      address: strOrNull(property, 'address') ?? '',
      assetName: asset == null ? null : str(asset, 'name'),
      slaStatus: str(json, 'sla_status'),
      slaDueAt: timeOrNull(json, 'sla_due_at'),
      updatedAt: time(json, 'updated_at'),
    );
  }

  final String id;
  final String title;
  final String status;
  final String priority;
  final String categoryName;
  final String propertyName;
  final String address;
  final String? assetName;
  final String slaStatus;
  final DateTime? slaDueAt;
  final DateTime updatedAt;
}

/// One entry of `allowed_actions`: what the server lets *me* do now.
class AllowedAction {
  const AllowedAction({
    required this.action,
    this.toStatus,
    this.reasonRequired = false,
    this.noteRequired = false,
    this.photoRequired = false,
  });

  factory AllowedAction.fromJson(Json json) => AllowedAction(
    action: str(json, 'action'),
    toStatus: strOrNull(json, 'to_status'),
    reasonRequired: boolean(json, 'reason_required'),
    noteRequired: boolean(json, 'note_required'),
    photoRequired: boolean(json, 'photo_required'),
  );

  final String action;
  final String? toStatus;
  final bool reasonRequired;
  final bool noteRequired;
  final bool photoRequired;

  bool get isTransition => action == 'transition' && toStatus != null;
}

class Visit {
  const Visit({
    required this.id,
    required this.technicianName,
    required this.startAt,
    required this.endAt,
    required this.status,
    required this.hasCompletionPhoto,
    this.customerAnswer,
  });

  factory Visit.fromJson(Json json) {
    // Older cached entries have no `customer_response`: no answer then.
    final answer = asJsonOrNull(json['customer_response']);
    return Visit(
      id: str(json, 'id'),
      technicianName: strOrNull(json, 'technician_name') ?? '',
      startAt: time(json, 'start_at'),
      endAt: time(json, 'end_at'),
      status: str(json, 'status'),
      hasCompletionPhoto: boolean(json, 'has_completion_photo'),
      customerAnswer: answer == null ? null : VisitAnswer.fromJson(answer),
    );
  }

  final String id;
  final String technicianName;
  final DateTime startAt;
  final DateTime endAt;
  final String status;

  /// Server verdict: a work photo of this visit exists (LIFE-05).
  final bool hasCompletionPhoto;

  /// The customer's answer to this visit (phase 14), null = no answer yet.
  final VisitAnswer? customerAnswer;
}

/// The customer confirmed the visit, or cannot attend and asks for another
/// window (phase 14). The technician only reads it.
class VisitAnswer {
  const VisitAnswer({
    required this.response,
    this.windowStart,
    this.windowEnd,
    this.comment,
  });

  factory VisitAnswer.fromJson(Json json) => VisitAnswer(
    response: str(json, 'response'),
    windowStart: timeOrNull(json, 'window_start_at'),
    windowEnd: timeOrNull(json, 'window_end_at'),
    comment: strOrNull(json, 'comment'),
  );

  /// CONFIRMED or CANNOT_ATTEND.
  final String response;
  final DateTime? windowStart;
  final DateTime? windowEnd;
  final String? comment;

  bool get confirmed => response == 'CONFIRMED';
}

class Sla {
  const Sla({
    required this.status,
    required this.isFinal,
    required this.dueAt,
    required this.remainingSeconds,
    required this.paused,
    required this.timezone,
  });

  factory Sla.fromJson(Json json) => Sla(
    status: str(json, 'status'),
    isFinal: boolean(json, 'final'),
    dueAt: timeOrNull(json, 'due_at'),
    remainingSeconds: intOrNull(json, 'remaining_seconds') ?? 0,
    paused: boolean(json, 'paused'),
    timezone: strOrNull(json, 'timezone') ?? 'Asia/Bishkek',
  );

  final String status;
  final bool isFinal;
  final DateTime? dueAt;
  final int remainingSeconds;
  final bool paused;
  final String timezone;
}

class FileInfo {
  const FileInfo({
    required this.id,
    required this.kind,
    required this.contentUrl,
    required this.uploadedByName,
    required this.createdAt,
  });

  factory FileInfo.fromJson(Json json) => FileInfo(
    id: str(json, 'id'),
    kind: str(json, 'kind'),
    contentUrl: str(json, 'content_url'),
    uploadedByName: strOrNull(json, 'uploaded_by_name') ?? '',
    createdAt: time(json, 'created_at'),
  );

  final String id;

  /// REQUEST (customer), EVIDENCE (work photo) or NOTE.
  final String kind;
  final String contentUrl;
  final String uploadedByName;
  final DateTime createdAt;

  // Files never change, so one id = one file (used as a provider key).
  @override
  bool operator ==(Object other) => other is FileInfo && other.id == id;

  @override
  int get hashCode => id.hashCode;
}

class TimelineEntry {
  const TimelineEntry({
    required this.at,
    required this.kind,
    required this.actorName,
    required this.summary,
    this.toStatus,
    this.body,
  });

  factory TimelineEntry.fromJson(Json json) {
    final details = asJsonOrNull(json['details']) ?? const <String, Object?>{};
    return TimelineEntry(
      at: time(json, 'at'),
      kind: str(json, 'kind'),
      actorName: strOrNull(json, 'actor_name'),
      summary: str(json, 'summary'),
      toStatus: strOrNull(details, 'to_status'),
      body: strOrNull(details, 'body'),
    );
  }

  final DateTime at;
  final String kind;
  final String? actorName;
  final String summary;

  /// STATUS_CHANGED only: the new status.
  final String? toStatus;

  /// NOTE only: the note text.
  final String? body;

  /// What happened, in words: "Status: In progress", "Note", ...
  String get title => kind == 'STATUS_CHANGED' && toStatus != null
      ? 'Status: ${statusLabel(toStatus!)}'
      : summary;
}

class JobDetail {
  const JobDetail({
    required this.id,
    required this.title,
    required this.description,
    required this.status,
    required this.priority,
    required this.categoryName,
    required this.propertyName,
    required this.address,
    required this.accessInstructions,
    required this.assetLabel,
    required this.assetStatus,
    required this.customerName,
    required this.visit,
    this.lastVisit,
    required this.sla,
    required this.attachments,
    required this.allowedActions,
    required this.timeline,
  });

  factory JobDetail.fromJson(Json json) {
    final property = asJson(json['property']);
    final asset = asJsonOrNull(json['asset']);
    final author = asJsonOrNull(json['author']);
    final visit = asJsonOrNull(json['current_assignment']);
    // Older cached entries have no `last_visit`: it is simply null then.
    final lastVisit = asJsonOrNull(json['last_visit']);
    return JobDetail(
      id: str(json, 'id'),
      title: str(json, 'title'),
      description: strOrNull(json, 'description') ?? '',
      status: str(json, 'status'),
      priority: str(json, 'priority'),
      categoryName: str(asJson(json['category']), 'name'),
      propertyName: str(property, 'name'),
      address: strOrNull(property, 'address') ?? '',
      accessInstructions: strOrNull(property, 'access_instructions') ?? '',
      assetLabel: asset == null
          ? null
          : '${str(asset, 'code')} · ${str(asset, 'name')}'
                '${strOrNull(asset, 'asset_type') == null ? '' : ' (${str(asset, 'asset_type')})'}',
      assetStatus: asset == null ? null : strOrNull(asset, 'status'),
      customerName: author == null ? null : strOrNull(author, 'name'),
      visit: visit == null ? null : Visit.fromJson(visit),
      lastVisit: lastVisit == null ? null : Visit.fromJson(lastVisit),
      sla: Sla.fromJson(asJson(json['sla'])),
      attachments: asJsonList(json['attachments'])
          .map(FileInfo.fromJson)
          .toList(),
      allowedActions: asJsonList(json['allowed_actions'])
          .map(AllowedAction.fromJson)
          .toList(),
      timeline: asJsonList(json['timeline'])
          .map(TimelineEntry.fromJson)
          .toList(),
    );
  }

  final String id;
  final String title;
  final String description;
  final String status;
  final String priority;
  final String categoryName;
  final String propertyName;
  final String address;
  final String accessInstructions;
  final String? assetLabel;
  final String? assetStatus;
  final String? customerName;
  final Visit? visit;

  /// The latest completed visit, given by the server when no visit is active
  /// (a completed or closed job still shows who came and when).
  final Visit? lastVisit;
  final Sla sla;
  final List<FileInfo> attachments;
  final List<AllowedAction> allowedActions;
  final List<TimelineEntry> timeline;

  List<AllowedAction> get transitions =>
      allowedActions.where((a) => a.isTransition).toList();

  bool can(String action) => allowedActions.any((a) => a.action == action);

  AllowedAction? transitionTo(String status) {
    for (final a in transitions) {
      if (a.toStatus == status) return a;
    }
    return null;
  }

  /// Work photos are accepted by the server only in these statuses.
  bool get acceptsWorkPhotos => status == 'IN_PROGRESS' || status == 'BLOCKED';
}

class EstimateLine {
  const EstimateLine({
    required this.description,
    required this.quantity,
    required this.lineTotalDisplay,
  });

  factory EstimateLine.fromJson(Json json) => EstimateLine(
    description: str(json, 'description'),
    quantity: integer(json, 'quantity'),
    lineTotalDisplay: str(json, 'line_total_display'),
  );

  final String description;
  final int quantity;
  final String lineTotalDisplay;
}

class Estimate {
  const Estimate({
    required this.id,
    required this.version,
    required this.status,
    required this.totalDisplay,
    required this.laborTotalDisplay,
    required this.lines,
  });

  factory Estimate.fromJson(Json json) => Estimate(
    id: str(json, 'id'),
    version: integer(json, 'version'),
    status: str(json, 'status'),
    totalDisplay: str(json, 'total_display'),
    laborTotalDisplay: str(json, 'labor_total_display'),
    lines: asJsonList(json['lines']).map(EstimateLine.fromJson).toList(),
  );

  final String id;
  final int version;

  /// AWAITING_APPROVAL, APPROVED, REJECTED (technicians never see DRAFT).
  final String status;
  final String totalDisplay;
  final String laborTotalDisplay;
  final List<EstimateLine> lines;
}

String estimateStatusLabel(String status) => switch (status) {
  'AWAITING_APPROVAL' => 'Waiting for customer approval',
  'APPROVED' => 'Approved',
  'REJECTED' => 'Rejected by the customer',
  'SUPERSEDED' => 'Replaced by a newer version',
  'DRAFT' => 'Draft',
  _ => status,
};

class Note {
  const Note({
    required this.id,
    required this.body,
    required this.visibility,
    required this.authorName,
    required this.createdAt,
  });

  factory Note.fromJson(Json json) => Note(
    id: str(json, 'id'),
    body: str(json, 'body'),
    visibility: str(json, 'visibility'),
    authorName: strOrNull(json, 'author_name') ?? '',
    createdAt: time(json, 'created_at'),
  );

  final String id;
  final String body;

  /// PUBLIC (the customer sees it) or INTERNAL (staff only).
  final String visibility;
  final String authorName;
  final DateTime createdAt;
}

class MaterialUsage {
  const MaterialUsage({
    required this.id,
    required this.itemCode,
    required this.itemName,
    required this.unit,
    required this.quantity,
    required this.totalDisplay,
    required this.createdByName,
    required this.createdAt,
    required this.onHandAfter,
  });

  factory MaterialUsage.fromJson(Json json) => MaterialUsage(
    id: str(json, 'id'),
    itemCode: str(json, 'item_code'),
    itemName: str(json, 'item_name'),
    unit: strOrNull(json, 'unit') ?? '',
    quantity: integer(json, 'quantity'),
    totalDisplay: strOrNull(json, 'total_display') ?? '',
    createdByName: strOrNull(json, 'created_by_name') ?? '',
    createdAt: time(json, 'created_at'),
    onHandAfter: intOrNull(json, 'on_hand_after'),
  );

  final String id;
  final String itemCode;
  final String itemName;
  final String unit;
  final int quantity;
  final String totalDisplay;
  final String createdByName;
  final DateTime createdAt;
  final int? onHandAfter;
}

class StockItem {
  const StockItem({
    required this.id,
    required this.code,
    required this.name,
    required this.unit,
    required this.onHand,
    required this.unitPriceDisplay,
  });

  factory StockItem.fromJson(Json json) => StockItem(
    id: str(json, 'id'),
    code: str(json, 'code'),
    name: str(json, 'name'),
    unit: strOrNull(json, 'unit') ?? '',
    onHand: integer(json, 'on_hand'),
    unitPriceDisplay: strOrNull(json, 'unit_price_display') ?? '',
  );

  final String id;
  final String code;
  final String name;
  final String unit;
  final int onHand;
  final String unitPriceDisplay;
}

/// Everything the detail screen shows, loaded together.
class JobBundle {
  const JobBundle({
    required this.detail,
    required this.estimates,
    required this.notes,
    required this.materials,
    this.cachedAt,
  });

  /// From the combined JSON `{detail, estimates, notes, materials}` (the
  /// four server answers; also the shape kept in the offline cache).
  factory JobBundle.fromJson(Json json, {DateTime? cachedAt}) => JobBundle(
    detail: JobDetail.fromJson(asJson(json['detail'])),
    estimates: Paged.fromJson(
      asJson(json['estimates']),
      Estimate.fromJson,
    ).items,
    notes: Paged.fromJson(asJson(json['notes']), Note.fromJson).items,
    materials: Paged.fromJson(
      asJson(json['materials']),
      MaterialUsage.fromJson,
    ).items,
    cachedAt: cachedAt,
  );

  final JobDetail detail;

  /// Null: fresh from the server. Otherwise the phone's offline copy, last
  /// synced at this time.
  final DateTime? cachedAt;

  /// Newest first (as the API returns them).
  final List<Estimate> estimates;
  final List<Note> notes;
  final List<MaterialUsage> materials;

  /// The version that decides whether work may start.
  Estimate? get currentEstimate {
    for (final e in estimates) {
      if (e.status != 'SUPERSEDED' && e.status != 'DRAFT') return e;
    }
    return null;
  }

  /// Why "Start work" is not offered, if an estimate is the reason.
  String? get startLockReason {
    if (detail.status != 'ACCEPTED') return null;
    final e = currentEstimate;
    if (e == null) return null;
    return switch (e.status) {
      'AWAITING_APPROVAL' =>
        'Start is locked: estimate v${e.version} is waiting for the '
            'customer\'s approval.',
      'REJECTED' =>
        'Start is locked: the customer rejected estimate v${e.version}. '
            'Wait for a new estimate from the dispatcher.',
      _ => null,
    };
  }
}

// ---- Commands -----------------------------------------------------------
// Each user action creates ONE command with a client command id and keeps it
// until the server confirms. A retry sends the same id, so the server stores
// the note/photo/write-off only once (API-03). Phase 12 queues these objects.

class TransitionCommand {
  const TransitionCommand({
    required this.toStatus,
    required this.expectedStatus,
    this.reason,
    this.note,
  });

  final String toStatus;

  /// The status I saw; the server answers 409 STATUS_CHANGED if it moved on.
  final String expectedStatus;
  final String? reason;
  final String? note;

  Json toJson() => {
    'to_status': toStatus,
    'expected_status': expectedStatus,
    if (reason != null) 'reason': reason,
    if (note != null) 'note': note,
  };
}

class NoteCommand {
  const NoteCommand({
    required this.clientCommandId,
    required this.body,
    required this.visibility,
  });

  final String clientCommandId;
  final String body;
  final String visibility;

  Json toJson() => {
    'body': body,
    'visibility': visibility,
    'client_command_id': clientCommandId,
  };
}

class PhotoCommand {
  const PhotoCommand({
    required this.clientCommandId,
    required this.bytes,
    required this.fileName,
  });

  final String clientCommandId;
  final Uint8List bytes;
  final String fileName;
}

class MaterialCommand {
  const MaterialCommand({
    required this.clientCommandId,
    required this.itemId,
    required this.quantity,
  });

  final String clientCommandId;
  final String itemId;
  final int quantity;

  Json toJson() => {
    'item_id': itemId,
    'quantity': quantity,
    'client_command_id': clientCommandId,
  };
}
