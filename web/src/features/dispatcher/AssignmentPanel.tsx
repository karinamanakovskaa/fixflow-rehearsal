"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, UserX } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { VisitResponseBadge } from "@/components/VisitResponseBadge";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle, Skeleton } from "@/components/ui/card";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { DateTimeField } from "@/components/ui/date-field";
import { Field, fieldDescribedBy, Input, Label, Select, Textarea } from "@/components/ui/form-controls";
import { ApiError, apiFetch } from "@/lib/api";
import { messageFor, rejectionMessages } from "@/lib/errors";
import { formatMinutes, formatTimeRange, isoToZonedLocal, plural, zonedLocalToIso } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { REASON_MAX, reasonSchema } from "@/lib/schemas";
import type { AllowedAction, Candidate, Page, RequestDetail, SlotSuggestion } from "@/lib/types";
import { newCommandId } from "@/lib/utils";

import { SlotSuggestions } from "./SlotSuggestions";

const DURATIONS = [30, 45, 60, 90, 120, 180, 240, 300, 360, 480];

interface Props {
  orgId: string;
  request: RequestDetail;
  timeZone: string;
  /** `assign` or `reschedule` from allowed_actions (the server decides which one). */
  mode: "assign" | "reschedule";
  /** The transition to TRIAGED that frees the visit, if the server offers it. */
  unassignAction: AllowedAction | null;
  defaultDurationMinutes: number;
  onChanged: (fresh: RequestDetail) => void;
  onUnassign: (reason: string | undefined) => Promise<unknown>;
  /** For tests: "now" used to pick the first suggested start. */
  now?: Date;
}

/**
 * First suggested start: the current visit or the customer's preferred time if still
 * ahead, else the server's next working slot in the org calendar (working hours, no
 * weekends or holidays, 30-minute grid); the next full hour only if the server has none.
 */
export function initialStart(req: RequestDetail, timeZone: string, now: Date): string {
  const current = req.current_assignment?.start_at;
  if (current && new Date(current) > now) return isoToZonedLocal(current, timeZone);
  if (req.preferred_start_at && new Date(req.preferred_start_at) > now) {
    return isoToZonedLocal(req.preferred_start_at, timeZone);
  }
  if (req.default_visit_start) return isoToZonedLocal(req.default_visit_start, timeZone);
  const next = new Date(now);
  next.setUTCMinutes(0, 0, 0);
  next.setUTCHours(next.getUTCHours() + 1);
  return isoToZonedLocal(next.toISOString(), timeZone);
}

function slotFrom(local: string, minutes: number, timeZone: string) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(local)) return null;
  const start = zonedLocalToIso(local, timeZone);
  const end = new Date(new Date(start).getTime() + minutes * 60_000).toISOString();
  return { start_at: start, end_at: end };
}

/**
 * SCHED-05/WEB-03: candidates for a chosen slot with skills, load and rejection reasons;
 * assign, reschedule (reason required) and unassign. The server re-checks everything:
 * a slot taken meanwhile answers 409 and the list is reloaded.
 */
export function AssignmentPanel({
  orgId,
  request,
  timeZone,
  mode,
  unassignAction,
  defaultDurationMinutes,
  onChanged,
  onUnassign,
  now,
}: Props) {
  const queryClient = useQueryClient();
  const [startLocal, setStartLocal] = useState(() => initialStart(request, timeZone, now ?? new Date()));
  const existing = request.current_assignment;
  const [duration, setDuration] = useState(() => {
    if (existing) return Math.round((Date.parse(existing.end_at) - Date.parse(existing.start_at)) / 60_000);
    return defaultDurationMinutes;
  });
  const [slot, setSlot] = useState(() => slotFrom(startLocal, duration, timeZone));
  const [slotError, setSlotError] = useState<string | undefined>();
  const [onlyAvailable, setOnlyAvailable] = useState(false);
  const [nameFilter, setNameFilter] = useState("");
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | undefined>();
  const [submitError, setSubmitError] = useState<{ message: string; reasons: string[] } | null>(null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  // One command id per attempt: a retry after a network error cannot book twice (API-03).
  const [commandId, setCommandId] = useState(newCommandId);
  const [unassignOpen, setUnassignOpen] = useState(false);
  const [unassignReason, setUnassignReason] = useState("");
  const [unassignError, setUnassignError] = useState<string | undefined>();
  const [unassigning, setUnassigning] = useState(false);
  // Reschedule: the technician of the suggestion the dispatcher picked is listed first.
  const [pickedTech, setPickedTech] = useState<string | null>(null);

  const candidatesKey = queryKeys.candidates(orgId, request.id, slot ?? {});
  const candidates = useQuery({
    queryKey: candidatesKey,
    queryFn: ({ signal }) =>
      apiFetch<Page<Candidate>>(`/requests/${request.id}/candidates`, {
        orgId,
        signal,
        query: { ...(slot ?? {}), limit: 100 },
      }),
    enabled: slot !== null,
  });

  const check = (e: React.FormEvent) => {
    e.preventDefault();
    const next = slotFrom(startLocal, duration, timeZone);
    if (!next) {
      setSlotError("Choose a date and a start time");
      return;
    }
    setSlotError(undefined);
    setSubmitError(null);
    if (slot && next.start_at === slot.start_at && next.end_at === slot.end_at) void candidates.refetch();
    else setSlot(next);
  };

  const choose = async (c: Candidate) => {
    if (!slot || pendingId) return;
    if (mode === "reschedule") {
      const parsed = reasonSchema.safeParse(reason);
      if (!parsed.success) {
        setReasonError(parsed.error.issues[0].message);
        return;
      }
      setReasonError(undefined);
    }
    setPendingId(c.technician_id);
    setSubmitError(null);
    try {
      const body = { technician_id: c.technician_id, ...slot, ...(mode === "reschedule" ? { reason: reason.trim() } : {}) };
      const fresh = await apiFetch<RequestDetail>(
        mode === "assign" ? `/requests/${request.id}/assignment` : `/requests/${request.id}/assignment/reschedule`,
        { method: "POST", orgId, idempotencyKey: commandId, body },
      );
      setCommandId(newCommandId());
      setReason("");
      toast.success(mode === "assign" ? `Assigned to ${c.full_name}` : `Visit moved (${c.full_name})`);
      onChanged(fresh);
    } catch (err) {
      setSubmitError({ message: messageFor(err), reasons: rejectionMessages(err) });
      if (err instanceof ApiError && err.status === 409) {
        // Someone else changed the schedule or the request: show the real state.
        setCommandId(newCommandId());
        void queryClient.invalidateQueries({ queryKey: queryKeys.candidatesAll(orgId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, request.id) });
      }
    } finally {
      setPendingId(null);
    }
  };

  const unassign = async () => {
    if (unassignAction?.reason_required) {
      const parsed = reasonSchema.safeParse(unassignReason);
      if (!parsed.success) {
        setUnassignError(parsed.error.issues[0].message);
        return;
      }
    }
    setUnassignError(undefined);
    setUnassigning(true);
    try {
      await onUnassign(unassignReason.trim() || undefined);
      setUnassignOpen(false);
      setUnassignReason("");
    } catch (err) {
      setUnassignError(messageFor(err));
    } finally {
      setUnassigning(false);
    }
  };

  const filter = nameFilter.trim().toLowerCase();
  const items = (candidates.data?.items ?? [])
    .filter((c) => !onlyAvailable || c.eligible)
    .filter((c) => !filter || c.full_name.toLowerCase().includes(filter) || c.skill_names.some((s) => s.toLowerCase().includes(filter)))
  if (pickedTech) items.sort((a, b) => Number(b.technician_id === pickedTech) - Number(a.technician_id === pickedTech));

  const pick = (s: SlotSuggestion) => {
    const minutes = Math.round((Date.parse(s.end_at) - Date.parse(s.start_at)) / 60_000);
    setStartLocal(isoToZonedLocal(s.start_at, timeZone));
    setDuration(minutes);
    setSlot({ start_at: s.start_at, end_at: s.end_at });
    setSlotError(undefined);
    setSubmitError(null);
    setPickedTech(s.technician_id);
    toast.info(`New time filled in. Give a reason and press “Move here” next to ${s.technician_name}.`);
  };
  const answer = existing?.customer_response ?? null;
  const eligibleCount = candidates.data?.items.filter((c) => c.eligible).length ?? 0;

  return (
    <Card aria-labelledby="assign-title">
      <CardTitle id="assign-title">{mode === "assign" ? "Assign a technician" : "Visit"}</CardTitle>
      {existing ? (
        <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
          <span>
            Now: <strong>{existing.technician_name}</strong>, {formatTimeRange(existing.start_at, existing.end_at, timeZone)} (
            {existing.status.toLowerCase()})
          </span>
          {unassignAction ? (
            <Button variant="outline" size="sm" onClick={() => setUnassignOpen(true)}>
              <UserX aria-hidden="true" />
              Remove assignment
            </Button>
          ) : null}
        </div>
      ) : null}

      {answer?.response === "CANNOT_ATTEND" ? (
        <div className="mb-4 flex flex-col gap-1 rounded-md border border-amber-400 bg-amber-50 p-3 text-sm text-amber-950 dark:bg-amber-950 dark:text-amber-50">
          <VisitResponseBadge answer={answer} timeZone={timeZone} className="w-fit" />
          {answer.comment ? <p>“{answer.comment}”</p> : null}
          <p>The best times below put this window first.</p>
        </div>
      ) : null}

      {mode === "assign" ? (
        <SlotSuggestions orgId={orgId} request={request} timeZone={timeZone} onChanged={onChanged} />
      ) : (
        <SlotSuggestions orgId={orgId} request={request} timeZone={timeZone} onChanged={onChanged} onPick={pick} />
      )}

      <form onSubmit={check} noValidate className="mb-4 flex flex-wrap items-end gap-3" aria-label="Visit time">
        <Field id="slot-start" label={mode === "assign" ? "Start" : "New start"} error={slotError} hint={`Time zone ${timeZone}`}>
          <DateTimeField
            id="slot-start"
            timeLabel={mode === "assign" ? "Start time (24 h)" : "New start time (24 h)"}
            value={startLocal}
            now={now}
            onChange={setStartLocal}
            invalid={Boolean(slotError)}
            describedBy={fieldDescribedBy("slot-start", slotError, true)}
          />
        </Field>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="slot-duration">Duration</Label>
          <Select id="slot-duration" className="w-36" value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
            {[...new Set([...DURATIONS, duration])]
              .sort((a, b) => a - b)
              .map((m) => (
                <option key={m} value={m}>
                  {formatMinutes(m)}
                </option>
              ))}
          </Select>
        </div>
        <Button type="submit" variant="secondary">
          Check technicians
        </Button>
      </form>

      {mode === "reschedule" ? (
        <div className="mb-4">
          <Field id="reschedule-reason" label="Reason for the change" required error={reasonError} hint="The technician and the history see it.">
            <Textarea
              id="reschedule-reason"
              rows={2}
              maxLength={REASON_MAX}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              aria-invalid={Boolean(reasonError)}
              aria-describedby={fieldDescribedBy("reschedule-reason", reasonError, true)}
            />
          </Field>
        </div>
      ) : null}

      {submitError ? (
        <div role="alert" className="mb-4 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          <p>{submitError.message}</p>
          {submitError.reasons.length > 0 ? (
            <ul className="mt-1 list-disc pl-5">
              {submitError.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <Label htmlFor="cand-filter">Filter by name or skill</Label>
          <Input id="cand-filter" className="w-56" value={nameFilter} onChange={(e) => setNameFilter(e.target.value)} />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={onlyAvailable} onChange={(e) => setOnlyAvailable(e.target.checked)} />
          Only available
        </label>
        {candidates.data ? (
          <span className="text-sm text-muted-foreground" aria-live="polite">
            {eligibleCount} of {candidates.data.total} can take this slot
          </span>
        ) : null}
      </div>

      {candidates.isPending && slot ? (
        <div aria-busy="true" aria-label="Loading technicians" className="flex flex-col gap-2">
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      ) : null}
      {candidates.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {messageFor(candidates.error)}
        </p>
      ) : null}

      {candidates.data ? (
        items.length === 0 ? (
          <p className="text-sm">No technician matches.</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label="Technicians" aria-busy={candidates.isFetching}>
            {items.map((c) => (
              <li key={c.technician_id} className="flex flex-col gap-2 rounded-md border p-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex min-w-0 flex-col gap-1 text-sm">
                  <span className="flex flex-wrap items-center gap-2 font-medium">
                    {c.full_name}
                    {c.eligible ? (
                      <Badge className="border-emerald-300 text-emerald-900 dark:text-emerald-100">
                        <CheckCircle2 aria-hidden="true" />
                        Available
                      </Badge>
                    ) : (
                      <Badge className="border-amber-400 text-amber-900 dark:text-amber-100">
                        <AlertTriangle aria-hidden="true" />
                        Not available
                      </Badge>
                    )}
                    {!c.is_active ? <Badge>Disabled</Badge> : null}
                  </span>
                  <span className="text-muted-foreground">
                    Skills: {c.skill_names.length ? c.skill_names.join(", ") : "none"}
                    {c.missing_skills.length ? ` · missing: ${c.missing_skills.join(", ")}` : ""}
                  </span>
                  <span className="text-muted-foreground">
                    Load: {plural(c.load.visits_day, "visit")}, {formatMinutes(c.load.minutes_day)} that day · {plural(c.load.visits_week, "visit")},{" "}
                    {formatMinutes(c.load.minutes_week)} that week
                  </span>
                  {c.rejections.length > 0 ? (
                    <ul className="list-disc pl-5 text-amber-900 dark:text-amber-200" aria-label={`Why ${c.full_name} cannot take it`}>
                      {c.rejections.map((r) => (
                        <li key={r.code}>{r.message}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
                {c.eligible ? (
                  <Button
                    size="sm"
                    disabled={pendingId !== null}
                    onClick={() => void choose(c)}
                    aria-label={`${mode === "assign" ? "Assign" : "Move the visit to"} ${c.full_name}`}
                  >
                    {pendingId === c.technician_id ? "Sending…" : mode === "assign" ? "Assign" : "Move here"}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )
      ) : null}

      <AlertDialog open={unassignOpen} onOpenChange={(o) => !unassigning && setUnassignOpen(o)}>
        <AlertDialogContent>
          <AlertDialogTitle>Remove the assignment?</AlertDialogTitle>
          <AlertDialogDescription>
            The visit is canceled, the technician is told, and the request goes back to “Triaged”.
          </AlertDialogDescription>
          <Field
            id="unassign-reason"
            label={unassignAction?.reason_required ? "Reason" : "Reason (optional)"}
            required={unassignAction?.reason_required}
            error={unassignError}
          >
            <Textarea
              id="unassign-reason"
              rows={2}
              maxLength={REASON_MAX}
              value={unassignReason}
              onChange={(e) => setUnassignReason(e.target.value)}
              aria-invalid={Boolean(unassignError)}
              aria-describedby={fieldDescribedBy("unassign-reason", unassignError)}
            />
          </Field>
          <DialogFooter>
            <AlertDialogCancel disabled={unassigning}>Back</AlertDialogCancel>
            <Button variant="destructive" disabled={unassigning} onClick={() => void unassign()}>
              {unassigning ? "Sending…" : "Remove assignment"}
            </Button>
          </DialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
