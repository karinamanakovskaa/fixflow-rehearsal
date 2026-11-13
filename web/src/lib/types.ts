/** TypeScript mirrors of the API schemas (backend/app/schemas). Times are ISO strings (UTC). */

export type Role = "CUSTOMER" | "DISPATCHER" | "ADMIN" | "TECHNICIAN";
export type Priority = "LOW" | "NORMAL" | "HIGH";
export type RequestStatus =
  | "SUBMITTED"
  | "TRIAGED"
  | "SCHEDULED"
  | "ACCEPTED"
  | "IN_PROGRESS"
  | "BLOCKED"
  | "COMPLETED"
  | "REOPENED"
  | "CLOSED"
  | "CANCELED";
export type SlaStatus = "ON_TRACK" | "AT_RISK" | "OVERDUE";
export type EstimateStatus =
  | "DRAFT"
  | "AWAITING_APPROVAL"
  | "APPROVED"
  | "REJECTED"
  | "SUPERSEDED";
export type FileKind = "REQUEST" | "EVIDENCE" | "NOTE";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface Membership {
  membership_id: string;
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  timezone: string;
  role: Role;
}

export interface Me {
  user: { id: string; email: string; full_name: string };
  memberships: Membership[];
  session: { client: "web" | "mobile"; expires_at: string };
}

export interface Ref {
  id: string;
  name: string;
}

export interface PropertyRef extends Ref {
  address: string;
}

export interface AssetRef {
  id: string;
  code: string;
  name: string;
  asset_type: string;
  status: "ACTIVE" | "OUT_OF_SERVICE" | "RETIRED";
}

export interface RequestListItem {
  id: string;
  title: string;
  status: RequestStatus;
  priority: Priority;
  category: Ref;
  property: PropertyRef;
  asset: AssetRef | null;
  technician_name: string | null;
  duplicate_of_id: string | null;
  sla_status: SlaStatus;
  sla_due_at: string | null;
  created_at: string;
  updated_at: string;
}

export type AllowedActionName =
  | "transition"
  | "assign"
  | "reschedule"
  | "triage"
  | "mark_duplicate"
  | "add_triage_note"
  | "add_note"
  | "use_material"
  | "decide_estimate"
  | "rate";

export interface AllowedAction {
  action: AllowedActionName;
  to_status: RequestStatus | null;
  reason_required: boolean;
  note_required: boolean;
  photo_required: boolean;
}

export interface TimelineEntry {
  at: string;
  kind: string;
  actor_name: string | null;
  summary: string;
  details: Record<string, unknown>;
}

export interface Sla {
  status: SlaStatus;
  final: boolean;
  priority: Priority;
  budget_seconds: number;
  used_seconds: number;
  remaining_seconds: number;
  due_at: string | null;
  at_risk_at: string | null;
  paused: boolean;
  paused_since: string | null;
  stopped_at: string | null;
  escalated_at: string | null;
  timezone: string;
}

export interface FileOut {
  id: string;
  request_id: string;
  kind: FileKind;
  note_id: string | null;
  content_type: string;
  size_bytes: number;
  width: number;
  height: number;
  original_name: string;
  uploaded_by_user_id: string;
  uploaded_by_name: string | null;
  created_at: string;
  content_url: string;
}

export interface Feedback {
  rating: number;
  comment: string;
  created_at: string;
}

export interface RequestDetail {
  id: string;
  organization: Ref;
  author: Ref | null;
  customer_membership_id: string | null;
  title: string;
  description: string;
  status: RequestStatus;
  priority: Priority;
  category: Ref;
  property: PropertyRef & { access_instructions: string };
  asset: AssetRef | null;
  preferred_start_at: string | null;
  preferred_end_at: string | null;
  duplicate_of: Ref | null;
  current_assignment: {
    id: string;
    technician_id: string;
    technician_name: string;
    start_at: string;
    end_at: string;
    status: string;
  } | null;
  completed_at: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
  sla: Sla;
  attachments: FileOut[];
  feedback: Feedback | null;
  allowed_actions: AllowedAction[];
  timeline: TimelineEntry[];
}

export interface EstimateLine {
  id: string;
  inventory_item_id: string | null;
  description: string;
  quantity: number;
  unit_price_tyiyn: number;
  line_total_tyiyn: number;
  unit_price_display: string;
  line_total_display: string;
}

export interface Estimate {
  id: string;
  request_id: string;
  version: number;
  status: EstimateStatus;
  supersedes_id: string | null;
  labor_minutes: number;
  labor_rate_display: string;
  labor_total_display: string;
  materials_total_display: string;
  total_display: string;
  currency: string;
  lines: EstimateLine[];
  created_by_name: string | null;
  created_at: string;
  submitted_at: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  rejection_reason: string | null;
}

export interface Note {
  id: string;
  request_id: string;
  kind: string;
  visibility: "PUBLIC" | "INTERNAL";
  body: string;
  author_user_id: string;
  author_name: string | null;
  created_at: string;
  attachments: FileOut[];
}

export interface Notification {
  id: string;
  type: string;
  title: string;
  request_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
  read_at: string | null;
}

export interface NotificationPage extends Page<Notification> {
  unread_count: number;
}

export interface Property {
  id: string;
  name: string;
  address: string;
  access_instructions: string;
  is_active: boolean;
}

export interface Asset {
  id: string;
  property_id: string;
  code: string;
  name: string;
  asset_type: string;
  status: "ACTIVE" | "OUT_OF_SERVICE" | "RETIRED";
}

export interface Category {
  id: string;
  name: string;
  description: string;
  default_duration_minutes: number;
}
