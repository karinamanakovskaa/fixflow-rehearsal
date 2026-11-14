"use client";

import { Star } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, fieldDescribedBy, Textarea } from "@/components/ui/form-controls";
import { messageFor } from "@/lib/errors";
import { STATUS_LABELS } from "@/lib/format";
import { COMMENT_MAX, NOTE_MAX, reasonSchema } from "@/lib/schemas";
import type { AllowedAction, RequestStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export interface TransitionInput {
  to_status: RequestStatus;
  reason?: string;
  note?: string;
  feedback?: { rating: number; comment: string };
}

export interface RatingInput {
  rating: number;
  comment: string;
}

interface RequestActionsProps {
  allowedActions: AllowedAction[];
  isCustomer: boolean;
  onTransition: (input: TransitionInput) => Promise<unknown>;
  onRate: (input: RatingInput) => Promise<unknown>;
  /** Targets offered elsewhere on the page (e.g. "Remove assignment" in the visit panel). */
  hiddenTargets?: readonly RequestStatus[];
}

interface Spec {
  key: string;
  label: string;
  title: string;
  description: string;
  variant: "default" | "destructive" | "outline";
  action: AllowedAction;
  withRating: boolean;
}

function specFor(a: AllowedAction, isCustomer: boolean): Spec | null {
  if (a.action === "rate") {
    return {
      key: "rate",
      label: "Rate the work",
      title: "Rate the work",
      description: "How satisfied are you with the result? You can rate a request once.",
      variant: "outline",
      action: a,
      withRating: true,
    };
  }
  if (a.action !== "transition" || !a.to_status) return null;
  // Completing needs work photos: technicians do it in the Android app.
  if (a.photo_required) return null;
  const to = a.to_status;
  const base = { key: `to-${to}`, action: a, withRating: false };
  switch (to) {
    case "CANCELED":
      return {
        ...base,
        label: "Cancel request",
        title: "Cancel this request?",
        description: "A canceled request cannot be opened again.",
        variant: "destructive",
      };
    case "CLOSED":
      return {
        ...base,
        label: isCustomer ? "Accept and close" : "Close request",
        title: "Close the request?",
        description: isCustomer
          ? "Close it if the work is done well. You can rate the work now (optional)."
          : "Closing ends the work on this request.",
        variant: "default",
        withRating: isCustomer,
      };
    case "TRIAGED":
      return {
        ...base,
        label: "Mark as triaged",
        title: "Mark the request as triaged?",
        description: "The request is checked and ready to be scheduled.",
        variant: "outline",
      };
    case "REOPENED":
      return {
        ...base,
        label: "Request rework",
        title: "Request rework",
        description: "Describe what is still wrong. The dispatcher will plan another visit.",
        variant: "outline",
      };
    default:
      return {
        ...base,
        label: `Move to “${STATUS_LABELS[to]}”`,
        title: `Move to “${STATUS_LABELS[to]}”?`,
        description: "The status changes for everyone involved.",
        variant: "outline",
      };
  }
}

/**
 * LIFE-09: only the actions the server offers in `allowed_actions` are shown; the server
 * checks each of them again when it is sent.
 */
export function RequestActions({ allowedActions, isCustomer, onTransition, onRate, hiddenTargets = [] }: RequestActionsProps) {
  const specs = allowedActions
    .filter((a) => !(a.action === "transition" && a.to_status && hiddenTargets.includes(a.to_status)))
    .map((a) => specFor(a, isCustomer))
    .filter((s): s is Spec => s !== null);
  const [openKey, setOpenKey] = useState<string | null>(null);
  if (specs.length === 0) return null;
  const open = specs.find((s) => s.key === openKey) ?? null;
  return (
    <div className="flex flex-wrap gap-2" aria-label="Actions" role="group">
      {specs.map((s) => (
        <Button key={s.key} variant={s.variant} onClick={() => setOpenKey(s.key)}>
          {s.label}
        </Button>
      ))}
      {open ? (
        <ActionDialog
          key={open.key}
          spec={open}
          onClose={() => setOpenKey(null)}
          onTransition={onTransition}
          onRate={onRate}
        />
      ) : null}
    </div>
  );
}

function ActionDialog({
  spec,
  onClose,
  onTransition,
  onRate,
}: {
  spec: Spec;
  onClose: () => void;
  onTransition: RequestActionsProps["onTransition"];
  onRate: RequestActionsProps["onRate"];
}) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const { action } = spec;
  const isRate = action.action === "rate";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pending) return;
    const next: Record<string, string> = {};
    if (action.reason_required) {
      const parsed = reasonSchema.safeParse(reason);
      if (!parsed.success) next.reason = parsed.error.issues[0].message;
    }
    if (action.note_required && !note.trim()) next.note = "Write a resolution note";
    if (isRate && rating === 0) next.rating = "Choose 1 to 5 stars";
    if (comment.trim().length > COMMENT_MAX) next.comment = `At most ${COMMENT_MAX} characters`;
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setPending(true);
    try {
      if (isRate) {
        await onRate({ rating, comment: comment.trim() });
      } else {
        await onTransition({
          to_status: action.to_status as RequestStatus,
          reason: reason.trim() || undefined,
          note: note.trim() || undefined,
          feedback: spec.withRating && rating > 0 ? { rating, comment: comment.trim() } : undefined,
        });
      }
      onClose();
    } catch (err) {
      // The dialog stays open with everything typed (e.g. after a 409 or an expired session).
      setErrors({ form: messageFor(err) });
    } finally {
      setPending(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && !pending && onClose()}>
      <DialogContent>
        <DialogTitle>{spec.title}</DialogTitle>
        <DialogDescription>{spec.description}</DialogDescription>
        <form onSubmit={submit} noValidate className="flex flex-col gap-4">
          {action.reason_required ? (
            <Field id="action-reason" label="Reason" required error={errors.reason}>
              <Textarea
                id="action-reason"
                rows={3}
                maxLength={1000}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                aria-invalid={Boolean(errors.reason)}
                aria-describedby={fieldDescribedBy("action-reason", errors.reason)}
              />
            </Field>
          ) : null}
          {action.note_required ? (
            <Field id="action-note" label="Resolution note" required error={errors.note}>
              <Textarea
                id="action-note"
                rows={3}
                maxLength={NOTE_MAX}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                aria-invalid={Boolean(errors.note)}
                aria-describedby={fieldDescribedBy("action-note", errors.note)}
              />
            </Field>
          ) : null}
          {spec.withRating ? (
            <>
              <StarRating value={rating} onChange={setRating} error={errors.rating} optional={!isRate} />
              <Field id="action-comment" label="Comment (optional)" error={errors.comment}>
                <Textarea
                  id="action-comment"
                  rows={2}
                  maxLength={COMMENT_MAX}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                />
              </Field>
            </>
          ) : null}
          {errors.form ? (
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
              {errors.form}
            </p>
          ) : null}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={pending}>
              Back
            </Button>
            <Button type="submit" variant={spec.variant === "destructive" ? "destructive" : "default"} disabled={pending}>
              {pending ? "Sending…" : spec.label}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** 1-5 stars as a radio group: keyboard (arrows) and screen readers work natively. */
export function StarRating({
  value,
  onChange,
  error,
  optional,
}: {
  value: number;
  onChange: (n: number) => void;
  error?: string;
  optional?: boolean;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5" aria-describedby={error ? "rating-error" : undefined}>
      <legend className="mb-1 text-sm font-medium">Rating{optional ? " (optional)" : ""}</legend>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} className="cursor-pointer rounded-md p-1 focus-within:outline-2 focus-within:outline-ring">
            <input
              type="radio"
              name="rating"
              value={n}
              checked={value === n}
              onChange={() => onChange(n)}
              className="sr-only"
            />
            <Star
              aria-hidden="true"
              className={cn("size-7", n <= value ? "fill-amber-400 text-amber-500" : "text-muted-foreground")}
            />
            <span className="sr-only">
              {n} {n === 1 ? "star" : "stars"}
            </span>
          </label>
        ))}
      </div>
      <p className="text-xs text-muted-foreground" aria-live="polite">
        {value > 0 ? `${value} of 5` : "Not rated"}
      </p>
      {error ? (
        <p id="rating-error" role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </fieldset>
  );
}
