"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertOctagon, AlertTriangle, CalendarDays, CircleDot, PauseCircle, Search, type LucideIcon } from "lucide-react";
import Link from "next/link";

import { Card, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { plural } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { OverdueItem, Page, RequestListItem, ScheduleOut } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/providers/session";

import { PageTitle, todayInZone } from "./common";
import { OPEN_STATUSES } from "./StaffRequestList";

interface Tile {
  key: string;
  label: string;
  hint: string;
  icon: LucideIcon;
  /** Query of GET /requests whose `total` is shown; also the link to the filtered list. */
  query: Record<string, string | string[]>;
  className?: string;
}

const TILES: Tile[] = [
  { key: "new", label: "New", hint: "Submitted, waiting for triage", icon: CircleDot, query: { status: ["SUBMITTED"] } },
  {
    key: "to-assign",
    label: "To schedule",
    hint: "Triaged or sent back for rework, no technician yet",
    icon: Search,
    query: { status: ["TRIAGED", "REOPENED"] },
  },
  { key: "blocked", label: "Blocked", hint: "Work is waiting for something", icon: PauseCircle, query: { status: ["BLOCKED"] } },
  {
    key: "at-risk",
    label: "SLA at risk",
    hint: "Open, 25% or less of the time left",
    icon: AlertTriangle,
    query: { status: OPEN_STATUSES, sla_status: ["AT_RISK"] },
    className: "border-amber-400",
  },
  {
    key: "overdue",
    label: "SLA overdue",
    hint: "Open and past the deadline",
    icon: AlertOctagon,
    query: { status: OPEN_STATUSES, sla_status: ["OVERDUE"] },
    className: "border-red-400",
  },
];

function listHref(query: Tile["query"]) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    (Array.isArray(value) ? value : [value]).forEach((v) => params.append(key, v));
  }
  return `/requests?${params.toString()}`;
}

function CountTile({ tile, orgId }: { tile: Tile; orgId: string }) {
  const params = { ...tile.query, limit: 1, offset: 0 };
  const { data, isError } = useQuery({
    queryKey: queryKeys.requestList(orgId, params),
    queryFn: ({ signal }) => apiFetch<Page<RequestListItem>>("/requests", { orgId, signal, query: params }),
  });
  const Icon = tile.icon;
  return (
    <li>
      <Link
        href={listHref(tile.query)}
        className={cn("flex h-full flex-col gap-1 rounded-lg border bg-card p-4 hover:bg-accent", tile.className)}
      >
        <span className="flex items-center gap-2 text-sm font-medium">
          <Icon className="size-4" aria-hidden="true" />
          {tile.label}
        </span>
        <span className="text-3xl font-semibold tabular-nums" aria-live="polite">
          {isError ? "—" : (data?.total ?? "…")}
        </span>
        <span className="text-xs text-muted-foreground">{tile.hint}</span>
      </Link>
    </li>
  );
}

/** WEB-03 overview: what needs the dispatcher now. Every number links to its list. */
export function Overview() {
  const { orgId, membership } = useSession();
  const timeZone = membership?.timezone ?? "UTC";
  const today = todayInZone(timeZone);

  const overdue = useQuery({
    queryKey: queryKeys.overdue(orgId ?? "", { limit: 1, offset: 0 }),
    queryFn: ({ signal }) => apiFetch<Page<OverdueItem>>("/sla/overdue", { orgId, signal, query: { limit: 1 } }),
    enabled: Boolean(orgId),
  });
  const scheduleParams = { date: today, view: "day" };
  const schedule = useQuery({
    queryKey: queryKeys.schedule(orgId ?? "", scheduleParams),
    queryFn: ({ signal }) => apiFetch<ScheduleOut>("/schedule", { orgId, signal, query: scheduleParams }),
    enabled: Boolean(orgId),
  });

  if (!orgId || !membership) return null;
  const visits = schedule.data?.technicians.flatMap((t) => t.assignments.filter((a) => a.is_active)) ?? [];
  const withConflicts = visits.filter((a) => a.conflicts.length > 0).length;
  const techniciansWithConflicts = schedule.data?.technicians.filter((t) => t.has_conflicts).length ?? 0;

  return (
    <div className="flex flex-col gap-4">
      <PageTitle>{membership.organization_name}: overview</PageTitle>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5" aria-label="Request counts">
        {TILES.map((tile) => (
          <CountTile key={tile.key} tile={tile} orgId={orgId} />
        ))}
      </ul>
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardTitle className="flex items-center gap-2">
            <CalendarDays className="size-5" aria-hidden="true" />
            Today
          </CardTitle>
          {schedule.isError ? (
            <p className="text-sm">The schedule cannot be loaded.</p>
          ) : (
            <p className="mb-3 text-sm">
              {schedule.data ? `${plural(visits.length, "active visit")} of ${plural(schedule.data.technicians.length, "technician")}` : "…"}
              {withConflicts > 0 || techniciansWithConflicts > 0
                ? ` · ${plural(withConflicts, "visit")} with a conflict`
                : schedule.data
                  ? " · no conflicts"
                  : ""}
            </p>
          )}
          <Link href="/schedule" className="text-sm text-primary underline underline-offset-4">
            Open the schedule
          </Link>
        </Card>
        <Card>
          <CardTitle className="flex items-center gap-2">
            <AlertOctagon className="size-5" aria-hidden="true" />
            Overdue queue
          </CardTitle>
          <p className="mb-3 text-sm">
            {overdue.isError ? "The queue cannot be loaded." : overdue.data ? `${plural(overdue.data.total, "open request")} past the deadline` : "… open requests past the deadline"}
          </p>
          <Link href="/overdue" className="text-sm text-primary underline underline-offset-4">
            Open the overdue queue
          </Link>
        </Card>
      </div>
    </div>
  );
}
