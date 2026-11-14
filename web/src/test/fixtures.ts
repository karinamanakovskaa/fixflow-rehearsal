import type { AllowedAction, Candidate, RequestDetail, RequestListItem } from "@/lib/types";

export function page<T>(items: T[], total = items.length) {
  return { items, total, limit: 20, offset: 0 };
}

export function action(name: AllowedAction["action"], extra: Partial<AllowedAction> = {}): AllowedAction {
  return { action: name, to_status: null, reason_required: false, note_required: false, photo_required: false, ...extra };
}

export const ORG_TZ = "Asia/Bishkek";

export function requestDetail(extra: Partial<RequestDetail> = {}): RequestDetail {
  return {
    id: "r-1111111-aaaa",
    organization: { id: "11111111-1111-4111-8111-111111111111", name: "Org A" },
    author: { id: "u-c", name: "Kanykei Customer" },
    customer_membership_id: "m-c",
    title: "Kitchen tap is leaking",
    description: "Water drips from the kitchen tap all day long.",
    status: "TRIAGED",
    priority: "NORMAL",
    category: { id: "c-1", name: "Plumbing repair" },
    property: { id: "p-1", name: "Tunduk Business Center", address: "1 Chui Ave", access_instructions: "" },
    asset: null,
    preferred_start_at: null,
    preferred_end_at: null,
    duplicate_of: null,
    current_assignment: null,
    completed_at: null,
    closed_at: null,
    created_at: "2026-11-10T04:00:00Z",
    updated_at: "2026-11-10T04:00:00Z",
    sla: {
      status: "ON_TRACK",
      final: false,
      priority: "NORMAL",
      budget_seconds: 86400,
      used_seconds: 3600,
      remaining_seconds: 82800,
      due_at: "2026-11-13T10:00:00Z",
      at_risk_at: "2026-11-13T04:00:00Z",
      paused: false,
      paused_since: null,
      stopped_at: null,
      escalated_at: null,
      timezone: ORG_TZ,
    },
    attachments: [],
    feedback: null,
    allowed_actions: [],
    timeline: [],
    ...extra,
  };
}

export function listItem(extra: Partial<RequestListItem> = {}): RequestListItem {
  return {
    id: "r-1111111-aaaa",
    title: "Kitchen tap is leaking",
    status: "TRIAGED",
    priority: "NORMAL",
    category: { id: "c-1", name: "Plumbing repair" },
    property: { id: "p-1", name: "Tunduk Business Center", address: "1 Chui Ave" },
    asset: null,
    technician_name: null,
    duplicate_of_id: null,
    sla_status: "ON_TRACK",
    sla_due_at: "2026-11-13T10:00:00Z",
    created_at: "2026-11-10T04:00:00Z",
    updated_at: "2026-11-10T04:00:00Z",
    ...extra,
  };
}

export function candidate(extra: Partial<Candidate> = {}): Candidate {
  return {
    technician_id: "t-1",
    full_name: "Azamat Technician",
    is_active: true,
    skill_names: ["Plumbing"],
    missing_skills: [],
    time_checked: true,
    eligible: true,
    rejections: [],
    load: { day: "2026-11-16", visits_day: 1, minutes_day: 60, visits_week: 3, minutes_week: 240 },
    ...extra,
  };
}
