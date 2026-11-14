"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Clock, Gauge, Sparkles, Target } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Skeleton } from "@/components/ui/card";
import { ApiError, apiFetch } from "@/lib/api";
import { messageFor, rejectionMessages } from "@/lib/errors";
import { formatMinutes, formatTimeRange } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { RequestDetail, SlotSuggestion, SlotSuggestionsOut } from "@/lib/types";
import { newCommandId } from "@/lib/utils";

interface Props {
  orgId: string;
  request: RequestDetail;
  timeZone: string;
  onChanged: (fresh: RequestDetail) => void;
  /**
   * Reschedule mode (phase 14): suggest a new time for the planned visit and hand the
   * chosen one to the reschedule form (a reason is still required there) instead of booking.
   */
  onPick?: (s: SlotSuggestion) => void;
}

/** Plain-language lines for one suggestion (the server sends machine-readable reasons). */
export function explain(s: SlotSuggestion): { window: string; sla: string; load: string } {
  const window =
    s.in_preferred_window === null
      ? "The customer gave no preferred time"
      : s.in_preferred_window
        ? "Inside the customer's preferred time"
        : "Outside the customer's preferred time";
  const m = s.sla_margin_minutes;
  const sla =
    m === null
      ? "No running SLA deadline"
      : m >= 0
        ? `Ends ${formatMinutes(m)} before the SLA deadline`
        : `Ends ${formatMinutes(-m)} after the SLA deadline`;
  const load =
    s.load_minutes_day === 0
      ? `No visits that day (${formatMinutes(s.available_minutes_day)} available)`
      : `${formatMinutes(s.load_minutes_day)} of visits that day (${formatMinutes(s.available_minutes_day)} available)`;
  return { window, sla, load };
}

/**
 * Smart Slot Finder (WEB-09): the server's 3 best times in the next 7 days, each with
 * the reasons. "Assign" uses the normal assignment endpoint, so every rule is checked
 * again; if the slot was taken meanwhile (409) the suggestions are computed again.
 */
export function SlotSuggestions({ orgId, request, timeZone, onChanged, onPick }: Props) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<{ message: string; reasons: string[] } | null>(null);
  // One command id per attempt: a retry after a network error cannot book twice (API-03).
  const [commandId, setCommandId] = useState(newCommandId);

  const reschedule = onPick !== undefined;
  const key = [...queryKeys.slotSuggestions(orgId, request.id), reschedule ? "reschedule" : "assign"] as const;
  const suggestions = useQuery({
    queryKey: key,
    queryFn: ({ signal }) =>
      apiFetch<SlotSuggestionsOut>(`/requests/${request.id}/slot-suggestions`, {
        orgId,
        signal,
        query: reschedule ? { reschedule: "true" } : undefined,
      }),
    enabled: open,
  });

  const assign = async (s: SlotSuggestion) => {
    if (onPick) {
      onPick(s);
      return;
    }
    const id = `${s.technician_id}-${s.start_at}`;
    if (pending) return;
    setPending(id);
    setError(null);
    try {
      const fresh = await apiFetch<RequestDetail>(`/requests/${request.id}/assignment`, {
        method: "POST",
        orgId,
        idempotencyKey: commandId,
        body: { technician_id: s.technician_id, start_at: s.start_at, end_at: s.end_at },
      });
      setCommandId(newCommandId());
      toast.success(`Assigned to ${s.technician_name}`);
      onChanged(fresh);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError({
          message: "This time is no longer free (someone booked it meanwhile). The suggestions were computed again.",
          reasons: rejectionMessages(err),
        });
        setCommandId(newCommandId());
        void queryClient.invalidateQueries({ queryKey: queryKeys.candidatesAll(orgId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, request.id) });
      } else {
        setError({ message: messageFor(err), reasons: rejectionMessages(err) });
      }
    } finally {
      setPending(null);
    }
  };

  if (!open) {
    return (
      <div className="mb-4">
        <Button variant="secondary" onClick={() => setOpen(true)}>
          <Sparkles aria-hidden="true" />
          Suggest the best time
        </Button>
      </div>
    );
  }

  const data = suggestions.data;
  return (
    <section aria-labelledby="suggest-title" className="mb-4 rounded-md border bg-muted/30 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 id="suggest-title" className="flex items-center gap-2 font-medium">
          <Sparkles className="size-4" aria-hidden="true" />
          Best times
        </h3>
        <Button variant="outline" size="sm" onClick={() => void suggestions.refetch()} disabled={suggestions.isFetching}>
          Recalculate
        </Button>
      </div>
      {data ? (
        <p className="mb-3 text-xs text-muted-foreground">
          Next 7 days, {formatMinutes(data.duration_minutes)} visit, technicians with every required skill. Ranked by:{" "}
          {data.ranking.join(" › ")}.
        </p>
      ) : null}

      {error ? (
        <div role="alert" className="mb-3 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          <p>{error.message}</p>
          {error.reasons.length > 0 ? (
            <ul className="mt-1 list-disc pl-5">
              {error.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {suggestions.isPending ? (
        <div aria-busy="true" aria-label="Finding the best times" className="grid gap-2 md:grid-cols-3">
          <Skeleton className="h-36" />
          <Skeleton className="h-36" />
          <Skeleton className="h-36" />
        </div>
      ) : null}
      {suggestions.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {messageFor(suggestions.error)}
        </p>
      ) : null}
      {data && data.items.length === 0 ? (
        <p className="text-sm">
          No free time in the next 7 days for a technician with the required skills. Check working hours and time off, or
          pick a time below by hand.
        </p>
      ) : null}
      {data && data.items.length > 0 ? (
        <ol className="grid gap-2 md:grid-cols-3" aria-label="Suggested times" aria-busy={suggestions.isFetching}>
          {data.items.map((s, i) => {
            const id = `${s.technician_id}-${s.start_at}`;
            const text = explain(s);
            return (
              <li key={id} className="flex flex-col gap-2 rounded-md border bg-card p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge>#{i + 1}</Badge>
                  <span className="font-medium">{s.technician_name}</span>
                  {s.reasons.includes("EARLIEST") ? <Badge>Earliest</Badge> : null}
                  {s.reasons.includes("LEAST_LOADED") ? <Badge>Least loaded</Badge> : null}
                </div>
                <p className="flex items-center gap-2">
                  <CalendarClock className="size-4 shrink-0" aria-hidden="true" />
                  {formatTimeRange(s.start_at, s.end_at, timeZone)}
                </p>
                <ul className="flex flex-col gap-1 text-muted-foreground">
                  <li className="flex items-center gap-2">
                    <Target className="size-4 shrink-0" aria-hidden="true" />
                    {text.window}
                  </li>
                  <li
                    className={
                      s.reasons.includes("AFTER_SLA_DUE")
                        ? "flex items-center gap-2 text-amber-900 dark:text-amber-200"
                        : "flex items-center gap-2"
                    }
                  >
                    <Clock className="size-4 shrink-0" aria-hidden="true" />
                    {text.sla}
                  </li>
                  <li className="flex items-center gap-2">
                    <Gauge className="size-4 shrink-0" aria-hidden="true" />
                    {text.load}
                  </li>
                </ul>
                <Button
                  size="sm"
                  className="mt-auto"
                  disabled={pending !== null}
                  onClick={() => void assign(s)}
                  aria-label={`${reschedule ? "Use for the new time:" : "Assign"} ${s.technician_name}, ${formatTimeRange(s.start_at, s.end_at, timeZone)}`}
                >
                  {pending === id ? "Sending…" : reschedule ? "Use this time" : "Assign"}
                </Button>
              </li>
            );
          })}
        </ol>
      ) : null}
    </section>
  );
}
