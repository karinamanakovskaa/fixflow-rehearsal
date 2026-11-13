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
};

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
