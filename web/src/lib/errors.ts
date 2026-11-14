import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "./api";

/** Plain-language texts for error codes the user can run into. */
const MESSAGES: Record<string, string> = {
  NETWORK_ERROR: "Cannot reach the server. Check your connection and try again.",
  UNAUTHENTICATED: "Your session has ended. Please sign in again.",
  SESSION_EXPIRED: "Your session has expired. Please sign in again.",
  SESSION_REVOKED: "You were signed out. Please sign in again.",
  ACCOUNT_DISABLED: "This account is disabled or has no active organization.",
  INVALID_CREDENTIALS: "Wrong email or password.",
  RATE_LIMITED: "Too many sign-in attempts. Wait a few minutes and try again.",
  FORBIDDEN_ROLE: "Your role in this organization does not allow this action.",
  ILLEGAL_TRANSITION: "This action is no longer possible: the request status has changed.",
  STATUS_CHANGED: "Someone changed this request a moment ago. The page now shows the latest state.",
  TRANSITION_FORBIDDEN_FOR_ROLE: "Your role cannot do this with the request.",
  REASON_REQUIRED: "Please give a reason.",
  TOO_MANY_PHOTOS: "A request can have at most 3 photos.",
  INVALID_IMAGE: "This file is not a valid JPEG, PNG or WebP image.",
  IMAGE_TOO_LARGE: "The image is too large (too many pixels).",
  FILE_TOO_LARGE: "The file is larger than 10 MB.",
  IDEMPOTENCY_KEY_REUSED: "This action was already sent with different data. Reload and try again.",
  ESTIMATE_NOT_AWAITING_APPROVAL: "This estimate was already decided or replaced. The page now shows the latest version.",
  REQUEST_FINAL: "This request is closed or canceled and can no longer change.",
  FEEDBACK_EXISTS: "You have already rated this request.",
  REQUEST_NOT_CLOSED: "Only a closed request can be rated.",
  FEEDBACK_NOT_ALLOWED: "A rating can only be given when you close the request.",
  REQUEST_NOT_FOUND: "This request does not exist or is not available to you.",
  ORG_NOT_FOUND: "This organization is not available to you.",
  VALIDATION_ERROR: "Some fields are not filled in correctly.",
  // Dispatcher workspace (phase 9).
  ASSIGNMENT_CONFLICT:
    "This technician was just booked for an overlapping visit by someone else. The candidate list is refreshed: choose another technician or time.",
  ASSIGNMENT_REJECTED:
    "This technician cannot take the visit any more. The candidate list is refreshed with the current reasons.",
  NOTHING_TO_RESCHEDULE: "Only a visit that has not started yet can be rescheduled.",
  // Customer visit confirmation (phase 14).
  VISIT_CHANGED: "The visit was moved or removed meanwhile. The page shows the current visit now.",
  VISIT_ALREADY_STARTED: "The visit time has already come. Please write a message to the dispatcher instead.",
  USE_ASSIGNMENT_ENDPOINT: "Assign a technician to schedule the request.",
  START_IN_PAST: "The visit cannot start in the past.",
  END_BEFORE_START: "The visit must end after it starts.",
  DURATION_TOO_SHORT: "A visit lasts at least 30 minutes.",
  TECHNICIAN_NOT_FOUND: "This technician does not exist or is not available.",
  DRAFT_EXISTS: "This request already has a draft estimate. Edit or withdraw it first.",
  ESTIMATE_IMMUTABLE: "A sent estimate cannot be changed. Create a new version instead.",
  ESTIMATE_NOT_DRAFT: "Only a draft can be sent. The page now shows the latest versions.",
  ESTIMATE_NOT_WITHDRAWABLE: "This estimate can no longer be withdrawn.",
  REQUEST_NOT_ESTIMABLE: "An estimate cannot be created for this request in its current status.",
  NO_CUSTOMER_TO_APPROVE: "This request has no customer who could approve an estimate.",
  INVENTORY_ITEM_NOT_FOUND: "This stock item does not exist in your organization.",
  ASSET_CODE_TAKEN: "Another piece of equipment in this organization already has this code.",
  ASSET_RETIRED: "Retired equipment cannot change any more.",
  ASSET_STATUS_INVALID: "This status change is not allowed.",
  ASSET_NOT_FOUND: "This equipment does not exist or is not available to you.",
  PROPERTY_NOT_FOUND: "This property does not exist or is not available to you.",
  DUPLICATE_CYCLE: "These requests would point at each other as duplicates. Choose the original request.",
  DUPLICATE_OF_SELF: "A request cannot be a duplicate of itself.",
  NO_CHANGES: "Nothing changed: choose a different category or priority.",
  CATEGORY_INACTIVE: "This category is switched off.",
  CATEGORY_NOT_FOUND: "This category does not exist.",
  // Admin workspace (phase 10b).
  LAST_ADMIN: "The organization must keep at least one active admin.",
  MEMBERSHIP_EXISTS: "This person is already a member of this organization.",
  USER_EXISTS: "An account with this email already exists.",
  SKILL_EXISTS: "A skill with this name already exists.",
  CATEGORY_EXISTS: "A category with this name already exists.",
  HOLIDAY_EXISTS: "This day is already a holiday.",
  ITEM_CODE_TAKEN: "Another stock item already has this code.",
  STOCK_LIMIT: "The stock level would exceed the allowed maximum.",
  ASSET_NOT_ACTIVE: "Maintenance can be planned only for active equipment.",
  INVALID_PERIOD: "The start date must not be after the end date.",
};

/** Reasons the server gave with an assignment error (`details.rejections[].message`). */
export function rejectionMessages(error: unknown): string[] {
  if (!(error instanceof ApiError)) return [];
  const list = error.details.rejections;
  if (!Array.isArray(list)) return [];
  return list
    .map((r) => (typeof r === "object" && r !== null ? (r as { message?: unknown }).message : null))
    .filter((m): m is string => typeof m === "string");
}

export function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    const known = MESSAGES[error.code];
    if (known) return known;
    if (error.status === 403) return "You do not have permission to do this.";
    if (error.status === 404) return "Not found, or not available to you.";
    if (error.status === 409) return error.message || "The data changed meanwhile. Reload and try again.";
    if (error.status >= 500) {
      return `Server error. Try again later${error.requestId ? ` (request id ${error.requestId})` : ""}.`;
    }
    return error.message || "Something went wrong.";
  }
  return "Something went wrong.";
}

/**
 * Puts 422 field errors from the server next to the matching form fields.
 * Returns true if at least one field got a message.
 */
export function applyFieldErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly Path<T>[],
): boolean {
  if (!(error instanceof ApiError) || error.status !== 422) return false;
  let applied = false;
  for (const [field, message] of Object.entries(error.fieldErrors)) {
    if ((fields as readonly string[]).includes(field)) {
      setError(field as Path<T>, { type: "server", message });
      applied = true;
    }
  }
  return applied;
}
