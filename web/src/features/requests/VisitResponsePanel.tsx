"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CalendarCheck2, CalendarX2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { DateTimeField } from "@/components/ui/date-field";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/components/ui/dialog";
import { Field, fieldDescribedBy, Textarea } from "@/components/ui/form-controls";
import { ApiError, apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatVisitWindow, isoToZonedLocal, zonedLocalToIso } from "@/lib/format";
import { COMMENT_MAX, visitRescheduleSchema, type VisitRescheduleValues } from "@/lib/schemas";
import type { RequestDetail, VisitResponse } from "@/lib/types";
import { queryKeys } from "@/lib/query-keys";
import { newCommandId } from "@/lib/utils";

interface Props {
  orgId: string;
  request: RequestDetail;
  /** `respond_visit` is in allowed_actions (the server decides; it checks again). */
  canRespond: boolean;
  timeZone: string;
  onChanged: (fresh: RequestDetail) => void;
}

type Errors = Partial<Record<keyof VisitRescheduleValues, string>>;

const EMPTY: VisitRescheduleValues = { preferred_start_at: "", preferred_end_at: "", comment: "" };

/**
 * Phase 14 (original feature): the customer confirms the planned visit or says the time
 * does not suit them and gives a new window, so the technician does not drive to an empty site.
 */
export function VisitResponsePanel({ orgId, request, canRespond, timeZone, onChanged }: Props) {
  const queryClient = useQueryClient();
  const visit = request.current_assignment;
  const answer = visit?.customer_response ?? null;
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<VisitRescheduleValues>(EMPTY);
  const [errors, setErrors] = useState<Errors>({});
  const [pending, setPending] = useState<VisitResponse | null>(null);
  // One command id per attempt: a retry after a network error is answered once (API-03).
  const [commandId, setCommandId] = useState(newCommandId);

  if (!visit || (!canRespond && !answer)) return null;

  const send = async (response: VisitResponse, window?: VisitRescheduleValues) => {
    if (pending) return;
    setPending(response);
    try {
      const fresh = await apiFetch<RequestDetail>(`/requests/${request.id}/visit-response`, {
        method: "POST",
        orgId,
        body: {
          assignment_id: visit.id,
          response,
          client_command_id: commandId,
          ...(window
            ? {
                preferred_start_at: zonedLocalToIso(window.preferred_start_at, timeZone),
                preferred_end_at: zonedLocalToIso(window.preferred_end_at, timeZone),
                comment: window.comment.trim() || null,
              }
            : {}),
        },
      });
      setCommandId(newCommandId());
      setOpen(false);
      toast.success(response === "CONFIRMED" ? "Thank you, the visit is confirmed" : "We asked the dispatcher for another time");
      onChanged(fresh);
    } catch (err) {
      // The server answered (refused): the next attempt is a new command. After a network
      // error the same id is kept, so a retry cannot be applied twice.
      if (err instanceof ApiError && err.status !== 0) setCommandId(newCommandId());
      if (err instanceof ApiError && err.status === 422) {
        const fields = err.fieldErrors;
        if (fields.preferred_start_at || fields.preferred_end_at) {
          setErrors({ preferred_start_at: fields.preferred_start_at, preferred_end_at: fields.preferred_end_at });
          return;
        }
      }
      if (err instanceof ApiError && err.status === 409) {
        // The visit changed meanwhile: show the current one.
        setOpen(false);
        void queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, request.id) });
      }
      toast.error(messageFor(err));
    } finally {
      setPending(null);
    }
  };

  const openReschedule = () => {
    // Start from the window the customer asked for before (if any).
    setValues(
      answer?.window_start_at && answer.window_end_at
        ? {
            preferred_start_at: isoToZonedLocal(answer.window_start_at, timeZone),
            preferred_end_at: isoToZonedLocal(answer.window_end_at, timeZone),
            comment: answer.comment ?? "",
          }
        : EMPTY,
    );
    setErrors({});
    setOpen(true);
  };

  const submitReschedule = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = visitRescheduleSchema.safeParse(values);
    if (!parsed.success) {
      const next: Errors = {};
      for (const issue of parsed.error.issues) {
        const key = issue.path[0] as keyof VisitRescheduleValues;
        next[key] ??= issue.message;
      }
      setErrors(next);
      return;
    }
    setErrors({});
    void send("CANNOT_ATTEND", parsed.data);
  };

  const when = formatVisitWindow(visit.start_at, visit.end_at, timeZone);
  return (
    <Card aria-labelledby="visit-answer-title">
      <CardTitle id="visit-answer-title">Visit: {when}</CardTitle>
      <p className="text-sm text-muted-foreground">Technician: {visit.technician_name}</p>

      {answer?.response === "CONFIRMED" ? (
        <p className="mt-3 flex items-center gap-2 text-sm font-medium" data-testid="visit-answer">
          <CalendarCheck2 className="size-4 text-emerald-700 dark:text-emerald-300" aria-hidden="true" />
          You confirmed this visit.
        </p>
      ) : null}
      {answer?.response === "CANNOT_ATTEND" ? (
        <div className="mt-3 flex flex-col gap-1 text-sm" data-testid="visit-answer">
          <p className="flex items-center gap-2 font-medium">
            <CalendarX2 className="size-4 text-amber-700 dark:text-amber-300" aria-hidden="true" />
            You asked to reschedule
            {answer.window_start_at && answer.window_end_at
              ? `: ${formatVisitWindow(answer.window_start_at, answer.window_end_at, timeZone)}`
              : ""}
            .
          </p>
          <p className="text-muted-foreground">The dispatcher will choose a new time and you will get a notification.</p>
        </div>
      ) : null}

      {canRespond ? (
        <div className="mt-4 flex flex-col gap-3">
          {!answer ? (
            <p className="text-sm">Will someone be on site at this time? Let us know so the technician does not come in vain.</p>
          ) : null}
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            {answer?.response !== "CONFIRMED" ? (
              <Button onClick={() => void send("CONFIRMED")} disabled={pending !== null} variant={answer ? "outline" : "default"}>
                <CalendarCheck2 aria-hidden="true" />
                {pending === "CONFIRMED" ? "Sending…" : answer ? "The planned time suits me after all" : "Confirm"}
              </Button>
            ) : null}
            <Button variant="outline" onClick={openReschedule} disabled={pending !== null}>
              <CalendarX2 aria-hidden="true" />
              {answer?.response === "CANNOT_ATTEND" ? "Change the time I asked for" : "Can't make it"}
            </Button>
          </div>
        </div>
      ) : null}

      <Dialog open={open} onOpenChange={(o) => pending === null && setOpen(o)}>
        <DialogContent>
          <DialogTitle>This time does not suit me</DialogTitle>
          <DialogDescription>
            Planned: {when}. Tell us when someone can let the technician in; the dispatcher will move the visit.
          </DialogDescription>
          <form noValidate className="flex flex-col gap-4" onSubmit={submitReschedule}>
            <Field id="visit-window-start" label="Suits me from" required error={errors.preferred_start_at}>
              <DateTimeField
                id="visit-window-start"
                timeLabel="Suits me from, hours (24 h)"
                value={values.preferred_start_at}
                onChange={(v) => setValues((s) => ({ ...s, preferred_start_at: v }))}
                invalid={Boolean(errors.preferred_start_at)}
                describedBy={fieldDescribedBy("visit-window-start", errors.preferred_start_at)}
              />
            </Field>
            <Field id="visit-window-end" label="Suits me until" required error={errors.preferred_end_at}>
              <DateTimeField
                id="visit-window-end"
                timeLabel="Suits me until, hours (24 h)"
                value={values.preferred_end_at}
                onChange={(v) => setValues((s) => ({ ...s, preferred_end_at: v }))}
                invalid={Boolean(errors.preferred_end_at)}
                describedBy={fieldDescribedBy("visit-window-end", errors.preferred_end_at)}
              />
            </Field>
            <Field id="visit-window-comment" label="Comment (optional)" error={errors.comment}>
              <Textarea
                id="visit-window-comment"
                rows={3}
                maxLength={COMMENT_MAX}
                value={values.comment}
                onChange={(e) => setValues((s) => ({ ...s, comment: e.target.value }))}
                aria-invalid={Boolean(errors.comment)}
                aria-describedby={fieldDescribedBy("visit-window-comment", errors.comment)}
              />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)} disabled={pending !== null}>
                Back
              </Button>
              <Button type="submit" disabled={pending !== null}>
                {pending === "CANNOT_ATTEND" ? "Sending…" : "Ask for this time"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
