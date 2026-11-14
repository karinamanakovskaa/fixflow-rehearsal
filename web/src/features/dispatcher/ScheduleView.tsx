"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CalendarCheck2, CalendarX2, ChevronLeft, ChevronRight, Plane, Users } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/EmptyState";
import { visitAnswerText } from "@/components/VisitResponseBadge";
import { Button } from "@/components/ui/button";
import { Badge, Card, Skeleton } from "@/components/ui/card";
import { DateField } from "@/components/ui/date-field";
import { Label } from "@/components/ui/form-controls";
import { useUrlState } from "@/hooks/useUrlState";
import { apiFetch } from "@/lib/api";
import { formatDay, formatTime, plural } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { ScheduleAssignment, ScheduleOut, TechnicianSchedule, TimeOff, VisitAnswer } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/providers/session";

import { addDays, CONFLICT_LABELS, ErrorCard, isIsoDate, PageTitle, todayInZone } from "./common";

const VISIT_STATUS: Record<string, { label: string; className: string }> = {
  SCHEDULED: { label: "Scheduled", className: "border-violet-300 bg-violet-50 dark:bg-violet-950" },
  ACCEPTED: { label: "Accepted", className: "border-violet-400 bg-violet-100 dark:bg-violet-900" },
  IN_PROGRESS: { label: "In progress", className: "border-amber-400 bg-amber-50 dark:bg-amber-950" },
  BLOCKED: { label: "Blocked", className: "border-orange-400 bg-orange-50 dark:bg-orange-950" },
  COMPLETED: { label: "Completed", className: "border-emerald-300 bg-emerald-50 dark:bg-emerald-950" },
};

function visitStyle(status: string) {
  return VISIT_STATUS[status] ?? { label: status.toLowerCase().replace(/_/g, " "), className: "border-zinc-300 bg-zinc-50 dark:bg-zinc-900" };
}

/** Local date ("2026-11-16") of an instant in the org zone. */
function localDay(iso: string, timeZone: string) {
  return todayInZone(timeZone, new Date(iso));
}

function timeOffOnDay(t: TimeOff, day: string, timeZone: string) {
  return localDay(t.start_at, timeZone) <= day && day <= localDay(new Date(Date.parse(t.end_at) - 1).toISOString(), timeZone);
}

/** SCHED-07: technicians' visits for a day or a week with statuses and conflicts. */
export function ScheduleView() {
  const { orgId, membership } = useSession();
  const timeZone = membership?.timezone ?? "UTC";
  const url = useUrlState();
  const today = todayInZone(timeZone);
  const day = isIsoDate(url.get("date")) ? url.get("date") : today;
  const view = url.get("view") === "week" ? "week" : "day";
  const params = { date: day, view };

  const { data, isPending, isError, error, refetch, isFetching } = useQuery({
    queryKey: queryKeys.schedule(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<ScheduleOut>("/schedule", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
  });

  const step = view === "week" ? 7 : 1;
  const go = (next: string) => url.set({ date: next === today ? null : next });
  const zone = data?.timezone ?? timeZone;
  const conflicts = data?.technicians.reduce((n, t) => n + t.assignments.filter((a) => a.conflicts.length > 0).length, 0) ?? 0;

  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Schedule</PageTitle>
      <div className="flex flex-wrap items-end gap-3" role="toolbar" aria-label="Schedule period">
        <div className="flex items-center gap-1">
          <Button variant="outline" size="sm" onClick={() => go(addDays(day, -step))} aria-label={view === "week" ? "Previous week" : "Previous day"}>
            <ChevronLeft aria-hidden="true" />
          </Button>
          <Button variant="outline" size="sm" onClick={() => go(today)}>
            Today
          </Button>
          <Button variant="outline" size="sm" onClick={() => go(addDays(day, step))} aria-label={view === "week" ? "Next week" : "Next day"}>
            <ChevronRight aria-hidden="true" />
          </Button>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="schedule-date">Date</Label>
          <DateField
            id="schedule-date"
            className="w-36"
            value={day}
            onChange={(v) => {
              if (isIsoDate(v)) go(v);
            }}
          />
        </div>
        <div className="flex gap-1" role="group" aria-label="View">
          {(["day", "week"] as const).map((v) => (
            <Button
              key={v}
              size="sm"
              variant={view === v ? "default" : "outline"}
              aria-pressed={view === v}
              onClick={() => url.set({ view: v === "day" ? null : v, date: url.get("date") || null })}
            >
              {v === "day" ? "Day" : "Week"}
            </Button>
          ))}
        </div>
        {data ? (
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {data.view === "week" ? `${formatDay(data.days[0])} – ${formatDay(data.days[data.days.length - 1])}` : formatDay(data.days[0])} ·{" "}
            {conflicts === 0 ? "no conflicts" : `${plural(conflicts, "visit")} with conflicts`} · times in {zone}
          </p>
        ) : null}
      </div>

      {isError ? <ErrorCard error={error} onRetry={() => void refetch()} /> : null}
      {isPending ? <Skeleton className="h-64" aria-label="Loading the schedule" /> : null}
      {data && data.technicians.length === 0 ? (
        <EmptyState
          icon={Users}
          title="No technicians in this organization."
          hint="An admin adds technicians on the Technicians page; their visits appear here."
        />
      ) : null}
      {data && data.technicians.length > 0 ? (
        <Card className="overflow-x-auto p-0 sm:p-0" aria-busy={isFetching}>
          {data.view === "day" ? <DayGrid data={data} timeZone={zone} /> : <WeekGrid data={data} timeZone={zone} />}
        </Card>
      ) : null}
      <Legend />
    </div>
  );
}

function TechnicianName({ t }: { t: TechnicianSchedule }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="font-medium">{t.full_name}</span>
      <div className="flex flex-wrap gap-1">
        {!t.is_active ? <Badge className="border-zinc-400">Disabled</Badge> : null}
        {t.has_conflicts ? (
          <Badge className="border-red-400 text-red-900 dark:text-red-100">
            <AlertTriangle aria-hidden="true" />
            Conflicts
          </Badge>
        ) : null}
      </div>
    </div>
  );
}

function Conflicts({ a }: { a: ScheduleAssignment }) {
  if (a.conflicts.length === 0) return null;
  return (
    <span className="flex items-start gap-1 text-xs font-medium text-red-800 dark:text-red-200">
      <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden="true" />
      <span>Conflict: {a.conflicts.map((c) => CONFLICT_LABELS[c] ?? c).join(", ")}</span>
    </span>
  );
}

/** Phase 14: the customer's answer, shown on the visit itself. */
function VisitAnswerLine({ answer, timeZone }: { answer: VisitAnswer; timeZone: string }) {
  const Icon = answer.response === "CONFIRMED" ? CalendarCheck2 : CalendarX2;
  return (
    <span
      className={cn(
        "flex items-start gap-1 text-xs font-medium",
        answer.response === "CONFIRMED" ? "text-emerald-800 dark:text-emerald-200" : "text-amber-900 dark:text-amber-200",
      )}
    >
      <Icon className="mt-0.5 size-3 shrink-0" aria-hidden="true" />
      <span>{visitAnswerText(answer, timeZone)}</span>
    </span>
  );
}

function VisitCard({ a, timeZone, className, style }: { a: ScheduleAssignment; timeZone: string; className?: string; style?: React.CSSProperties }) {
  const s = visitStyle(a.status);
  const answer = a.is_active ? (a.customer_response ?? null) : null;
  return (
    <Link
      href={`/requests/${a.request_id}`}
      style={style}
      className={cn(
        "flex flex-col gap-0.5 overflow-hidden rounded-md border p-1.5 text-xs hover:ring-2 hover:ring-ring",
        s.className,
        a.conflicts.length > 0 && "border-2 border-red-500",
        !a.is_active && "opacity-70",
        className,
      )}
      title={`${a.request_title} · ${formatTime(a.start_at, timeZone)}–${formatTime(a.end_at, timeZone)}${answer ? ` · ${visitAnswerText(answer, timeZone)}` : ""}`}
    >
      <span className="font-medium">
        {formatTime(a.start_at, timeZone)}–{formatTime(a.end_at, timeZone)} · {s.label}
      </span>
      <span className="truncate">{a.request_title}</span>
      {answer ? <VisitAnswerLine answer={answer} timeZone={timeZone} /> : null}
      <Conflicts a={a} />
    </Link>
  );
}

function DayGrid({ data, timeZone }: { data: ScheduleOut; timeZone: string }) {
  const dayStart = Date.parse(data.start_at);
  const minutesOf = (iso: string) => (Date.parse(iso) - dayStart) / 60_000;
  // Show 07:00-21:00, widened to everything that happens that day.
  let from = 7 * 60;
  let to = 21 * 60;
  for (const t of data.technicians) {
    for (const a of t.assignments) {
      from = Math.min(from, Math.floor(minutesOf(a.start_at) / 60) * 60);
      to = Math.max(to, Math.ceil(minutesOf(a.end_at) / 60) * 60);
    }
  }
  from = Math.max(0, from);
  to = Math.min(24 * 60, to);
  const span = to - from;
  const pos = (startIso: string, endIso: string) => {
    const s = Math.max(from, minutesOf(startIso));
    const e = Math.min(to, minutesOf(endIso));
    return { left: `${((s - from) / span) * 100}%`, width: `${(Math.max(e - s, 0) / span) * 100}%` };
  };
  const hours = Array.from({ length: span / 60 }, (_, i) => from + i * 60);

  return (
    <table className="w-full min-w-[56rem] border-collapse text-sm">
      <caption className="sr-only">Visits per technician on {formatDay(data.days[0])}</caption>
      <thead>
        <tr className="border-b">
          <th scope="col" className="w-44 p-2 text-left font-medium">
            Technician
          </th>
          <th scope="col" className="p-0">
            <div className="relative h-6">
              {hours.map((h) => (
                <span
                  key={h}
                  className="absolute top-1 text-xs font-normal text-muted-foreground"
                  style={{ left: `${((h - from) / span) * 100}%` }}
                >
                  {String(Math.floor(h / 60)).padStart(2, "0")}:00
                </span>
              ))}
            </div>
          </th>
        </tr>
      </thead>
      <tbody>
        {data.technicians.map((t) => {
          const off = t.time_off;
          return (
            <tr key={t.technician_id} className="border-b align-top">
              <th scope="row" className="p-2 text-left font-normal">
                <TechnicianName t={t} />
                {t.availability.length === 0 ? <span className="text-xs text-muted-foreground">Not working this day</span> : null}
              </th>
              <td className="p-0">
                <div className="relative h-24 bg-zinc-100 dark:bg-zinc-900" aria-label={`Timeline of ${t.full_name}`}>
                  {t.availability.map((w) => (
                    <div
                      key={w.start_at}
                      className="absolute inset-y-0 bg-background"
                      style={pos(w.start_at, w.end_at)}
                      title={`Working ${formatTime(w.start_at, timeZone)}–${formatTime(w.end_at, timeZone)}`}
                    />
                  ))}
                  {off.map((o) => (
                    <div
                      key={o.id}
                      className="absolute inset-y-0 flex items-start gap-1 border-x border-dashed border-sky-500 bg-[repeating-linear-gradient(45deg,transparent,transparent_6px,rgba(14,165,233,0.15)_6px,rgba(14,165,233,0.15)_12px)] p-1 text-xs text-sky-900 dark:text-sky-100"
                      style={pos(o.start_at, o.end_at)}
                    >
                      <Plane className="size-3 shrink-0" aria-hidden="true" />
                      <span className="truncate">Time off{o.reason ? `: ${o.reason}` : ""}</span>
                    </div>
                  ))}
                  {t.assignments.map((a) => (
                    <VisitCard key={a.id} a={a} timeZone={timeZone} className="absolute top-6 bottom-1 min-w-20" style={pos(a.start_at, a.end_at)} />
                  ))}
                  {t.assignments.length === 0 ? (
                    <span className="absolute top-8 left-2 text-xs text-muted-foreground">No visits</span>
                  ) : null}
                </div>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function WeekGrid({ data, timeZone }: { data: ScheduleOut; timeZone: string }) {
  return (
    <table className="w-full min-w-[64rem] table-fixed border-collapse text-sm">
      <caption className="sr-only">
        Visits per technician, {formatDay(data.days[0])} – {formatDay(data.days[data.days.length - 1])}
      </caption>
      <thead>
        <tr className="border-b">
          <th scope="col" className="w-40 p-2 text-left font-medium">
            Technician
          </th>
          {data.days.map((d) => (
            <th key={d} scope="col" className="p-2 text-left font-medium">
              {formatDay(d)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {data.technicians.map((t) => (
          <tr key={t.technician_id} className="border-b align-top">
            <th scope="row" className="p-2 text-left font-normal">
              <TechnicianName t={t} />
            </th>
            {data.days.map((d) => {
              const windows = t.availability.filter((w) => w.day === d);
              const off = t.time_off.filter((o) => timeOffOnDay(o, d, timeZone));
              const visits = t.assignments.filter((a) => localDay(a.start_at, timeZone) === d);
              return (
                <td key={d} className={cn("border-l p-1.5", windows.length === 0 && "bg-zinc-100 dark:bg-zinc-900")}>
                  <div className="flex flex-col gap-1">
                    <span className="text-xs text-muted-foreground">
                      {windows.length === 0
                        ? "Day off"
                        : windows.map((w) => `${formatTime(w.start_at, timeZone)}–${formatTime(w.end_at, timeZone)}`).join(", ")}
                    </span>
                    {off.map((o) => (
                      <span key={o.id} className="flex items-center gap-1 rounded border border-dashed border-sky-500 px-1 text-xs text-sky-900 dark:text-sky-100">
                        <Plane className="size-3" aria-hidden="true" />
                        Time off{o.reason ? `: ${o.reason}` : ""}
                      </span>
                    ))}
                    {visits.map((a) => (
                      <VisitCard key={a.id} a={a} timeZone={timeZone} />
                    ))}
                  </div>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Legend() {
  return (
    <ul className="flex flex-wrap gap-3 text-xs text-muted-foreground" aria-label="Legend">
      {Object.entries(VISIT_STATUS).map(([key, s]) => (
        <li key={key} className="flex items-center gap-1">
          <span className={cn("inline-block size-3 rounded-sm border", s.className)} aria-hidden="true" />
          {s.label}
        </li>
      ))}
      <li className="flex items-center gap-1">
        <span className="inline-block size-3 rounded-sm border-2 border-red-500" aria-hidden="true" />
        Conflict (always named in text)
      </li>
      <li className="flex items-center gap-1">
        <Plane className="size-3" aria-hidden="true" />
        Time off
      </li>
      <li className="flex items-center gap-1">
        <span className="inline-block size-3 rounded-sm bg-zinc-200 dark:bg-zinc-800" aria-hidden="true" />
        Outside working hours
      </li>
    </ul>
  );
}
