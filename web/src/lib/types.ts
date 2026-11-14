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

export type VisitResponse = "CONFIRMED" | "CANNOT_ATTEND";

/** Phase 14: the customer's answer to one planned visit. */
export interface VisitAnswer {
  response: VisitResponse;
  responded_at: string;
  /** CANNOT_ATTEND only: the new window the customer asks for. */
  window_start_at: string | null;
  window_end_at: string | null;
  comment: string | null;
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
  /** Phase 14: the active visit and the customer's answer to it. */
  visit_start_at?: string | null;
  visit_end_at?: string | null;
  visit_response?: VisitAnswer | null;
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
  | "respond_visit"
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
    /** Phase 14: null = the customer has not answered this visit yet. */
    customer_response?: VisitAnswer | null;
  } | null;
  /** Latest COMPLETED visit, given only when there is no active one. */
  last_visit?: {
    id: string;
    technician_id: string;
    technician_name: string;
    start_at: string;
    end_at: string;
    status: string;
  } | null;
  /** Staff only: next working slot in the org calendar (default start of a new visit). */
  default_visit_start?: string | null;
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
  labor_rate_tyiyn_per_hour: number;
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

export type AssetStatus = "ACTIVE" | "OUT_OF_SERVICE" | "RETIRED";

export interface PropertyOut extends Property {
  customer_membership_id: string | null;
  created_at: string;
}

export interface AssetOut extends Asset {
  serial_number: string | null;
  installed_on: string | null;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface RequestBrief {
  id: string;
  title: string;
  status: RequestStatus;
  priority: Priority;
  created_at: string;
  completed_at: string | null;
}

export interface AssetDetail extends AssetOut {
  property: PropertyOut;
  open_requests: RequestBrief[];
  last_completed: RequestBrief | null;
  next_planned: { plan_id: string; title: string; date: string } | null;
}

export interface AssetHistoryEntry {
  id: string;
  occurred_at: string;
  event_type: string;
  summary: string;
  request_id: string | null;
  request_title: string | null;
  actor_user_id: string | null;
  actor_name: string | null;
}

/** Why a technician cannot take a visit (same codes as the assignment error). */
export interface Rejection {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface Candidate {
  technician_id: string;
  full_name: string;
  is_active: boolean;
  skill_names: string[];
  missing_skills: string[];
  time_checked: boolean;
  eligible: boolean;
  rejections: Rejection[];
  load: { day: string; visits_day: number; minutes_day: number; visits_week: number; minutes_week: number };
}

export interface ScheduleWindow {
  day: string;
  start_at: string;
  end_at: string;
}

export interface TimeOff {
  id: string;
  technician_id: string;
  start_at: string;
  end_at: string;
  reason: string;
}

export type ScheduleConflict = "OUTSIDE_AVAILABILITY" | "TIME_OFF" | "TECHNICIAN_INACTIVE" | "OVERLAP";

export interface ScheduleAssignment {
  id: string;
  request_id: string;
  request_title: string;
  request_status: RequestStatus;
  status: string;
  is_active: boolean;
  start_at: string;
  end_at: string;
  timezone: string;
  conflicts: string[];
  customer_response?: VisitAnswer | null;
}

export interface TechnicianSchedule {
  technician_id: string;
  full_name: string;
  is_active: boolean;
  availability: ScheduleWindow[];
  time_off: TimeOff[];
  assignments: ScheduleAssignment[];
  has_conflicts: boolean;
}

export interface ScheduleOut {
  view: "day" | "week";
  timezone: string;
  days: string[];
  start_at: string;
  end_at: string;
  technicians: TechnicianSchedule[];
}

export interface OverdueItem {
  id: string;
  title: string;
  status: RequestStatus;
  priority: Priority;
  property_name: string;
  technician_name: string | null;
  due_at: string;
  paused: boolean;
  escalated_at: string | null;
}

export interface EstimateLineIn {
  inventory_item_id?: string | null;
  description: string;
  quantity: number;
  unit_price_tyiyn: number;
}

export interface EstimateIn {
  labor_minutes: number;
  labor_rate_tyiyn_per_hour: number;
  lines: EstimateLineIn[];
}

// --- Smart Slot Finder (WEB-09) ---------------------------------------------------------

export type SlotReason =
  | "IN_PREFERRED_WINDOW"
  | "OUTSIDE_PREFERRED_WINDOW"
  | "NO_PREFERRED_WINDOW"
  | "BEFORE_SLA_DUE"
  | "AFTER_SLA_DUE"
  | "NO_SLA_DUE"
  | "LEAST_LOADED"
  | "EARLIEST";

export interface SlotSuggestion {
  technician_id: string;
  technician_name: string;
  start_at: string;
  end_at: string;
  in_preferred_window: boolean | null;
  sla_margin_minutes: number | null;
  load_minutes_day: number;
  available_minutes_day: number;
  reasons: SlotReason[];
}

export interface SlotSuggestionsOut {
  items: SlotSuggestion[];
  duration_minutes: number;
  timezone: string;
  searched_from: string;
  searched_to: string;
  ranking: string[];
}

// --- Reports (REPORT-01..06) --------------------------------------------------------------

export interface ReportPeriod {
  date_from: string;
  date_to: string;
  days: number;
  timezone: string;
  start_at: string;
  end_at: string;
}

export interface UtilizationTotals {
  technicians: number;
  scheduled_minutes: number;
  available_minutes: number;
  utilization_pct: number | null;
  overloaded: boolean;
}

export interface UpcomingVisit {
  assignment_id: string;
  request_id: string;
  request_title: string;
  technician_id: string;
  technician_name: string;
  start_at: string;
  end_at: string;
  status: string;
}

export interface DashboardReport {
  period: ReportPeriod;
  by_status: { status: RequestStatus; count: number }[];
  open_count: number;
  overdue_count: number;
  completed_in_period: number;
  upcoming_visits: UpcomingVisit[];
  utilization: UtilizationTotals;
}

export interface DailyReport {
  period: ReportPeriod;
  unit: string;
  days: { date: string; created: number; completed: number }[];
  by_priority: { priority: Priority; count: number }[];
  by_category: { category_id: string; category_name: string; count: number }[];
}

export interface TechnicianUtilization {
  technician_id: string;
  name: string;
  scheduled_minutes: number;
  available_minutes: number;
  utilization_pct: number | null;
  overloaded: boolean;
}

export interface UtilizationReport {
  period: ReportPeriod;
  methodology: string;
  totals: UtilizationTotals;
  items: TechnicianUtilization[];
  total: number;
  limit: number;
  offset: number;
}

export interface CostsReport {
  period: ReportPeriod;
  currency: string;
  approved_estimates_count: number;
  approved_estimates_total_tyiyn: number;
  approved_estimates_total_display: string;
  materials_used_count: number;
  materials_used_total_tyiyn: number;
  materials_used_total_display: string;
}

// ---- Admin workspace (phase 10b, WEB-04) ----

export interface OrgSettings {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  currency: string;
}

/** One weekly interval in the org (or technician) time zone; 0 = Monday. Times are "HH:MM:SS". */
export interface WeeklyInterval {
  weekday: number;
  start_time: string;
  end_time: string;
}

export interface WorkingHours {
  intervals: WeeklyInterval[];
}

export interface Holiday {
  id: string;
  day: string;
  name: string;
}

export interface Member {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  technician_profile_id: string | null;
}

export interface Skill {
  id: string;
  name: string;
  is_active: boolean;
}

export interface AdminCategory {
  id: string;
  name: string;
  description: string;
  default_duration_minutes: number;
  is_active: boolean;
  required_skill_ids: string[];
}

export interface AdminTechnician {
  id: string;
  membership_id: string;
  user_id: string;
  full_name: string;
  email: string;
  notes: string;
  is_active: boolean;
  skill_ids: string[];
  availability: WeeklyInterval[];
}

export interface TimeOff {
  id: string;
  technician_id: string;
  start_at: string;
  end_at: string;
  reason: string;
}

export interface InventoryItem {
  id: string;
  code: string;
  name: string;
  unit: string;
  on_hand: number;
  reorder_threshold: number;
  is_low_stock: boolean;
  unit_price_tyiyn: number;
  unit_price_display: string;
  is_active: boolean;
  updated_at: string;
}

export interface Restock {
  id: string;
  item_id: string;
  quantity: number;
  reason: string;
  created_by_user_id: string;
  created_by_name: string | null;
  created_at: string;
  on_hand_after: number | null;
}

export type PlanFrequency = "WEEKLY" | "MONTHLY";

export interface MaintenancePlan {
  id: string;
  asset_id: string;
  asset_code: string;
  asset_name: string;
  asset_status: AssetStatus;
  category_id: string;
  category_name: string;
  title: string;
  description: string;
  priority: Priority;
  first_date: string;
  frequency: PlanFrequency;
  is_active: boolean;
  next_occurrence: string | null;
  generated_count: number;
  last_occurrence_date: string | null;
  created_at: string;
  updated_at: string;
}

export interface PlanRequestItem {
  id: string;
  occurrence_date: string;
  title: string;
  status: RequestStatus;
  priority: Priority;
  created_at: string;
  completed_at: string | null;
}

export interface GenerateResult {
  as_of: string | null;
  organizations: number;
  plans_checked: number;
  created: number;
  already_existing: number;
  skipped: { plan_id: string; reason: string }[];
  created_request_ids: string[];
}

export interface AuditEvent {
  id: string;
  created_at: string;
  actor_user_id: string | null;
  actor_name: string | null;
  action: string;
  object_type: string;
  object_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  request_id: string | null;
  ip: string | null;
}

export interface AuditFacets {
  actions: string[];
  object_types: string[];
}
