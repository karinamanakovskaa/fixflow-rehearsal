"use client";

import { type QueryClient, useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { AuthGate } from "@/features/auth/AuthGate";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { queryKeys } from "@/lib/query-keys";
import type { AssetStatus, Role, ScheduleOut } from "@/lib/types";

export const STAFF_ROLES: readonly Role[] = ["DISPATCHER", "ADMIN"];

/** Dispatcher/admin pages. Hiding is a convenience: the server answers 403 anyway (ROLE-04). */
export function StaffOnly({ children }: { children: ReactNode }) {
  return <AuthGate roles={STAFF_ROLES}>{children}</AuthGate>;
}

export function isStaff(role: Role | undefined): boolean {
  return role === "DISPATCHER" || role === "ADMIN";
}

/**
 * After a dispatcher command: every view that shows requests reads the canonical state
 * again (lists, details, schedule, overdue queue, candidates, asset pages) — no reload.
 */
export function invalidateRequestViews(client: QueryClient, orgId: string) {
  for (const key of [
    queryKeys.requests(orgId),
    queryKeys.schedules(orgId),
    queryKeys.overdueAll(orgId),
    queryKeys.candidatesAll(orgId),
    queryKeys.assetsAll(orgId),
    queryKeys.reports(orgId),
  ]) {
    void client.invalidateQueries({ queryKey: key });
  }
}

export function ErrorCard({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  return (
    <Card role="alert">
      {title ? <CardTitle>{title}</CardTitle> : null}
      <p className="mb-3 text-sm">{messageFor(error)}</p>
      {onRetry ? (
        <Button variant="outline" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </Card>
  );
}

export function Pager({
  total,
  limit,
  offset,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit && offset === 0) return null;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-2">
      <Button variant="outline" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        Previous
      </Button>
      <span className="text-sm" aria-live="polite">
        {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total}
      </span>
      <Button variant="outline" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
        Next
      </Button>
    </nav>
  );
}

/** Today's local date ("2026-11-14") in the organization's time zone. */
export function todayInZone(timeZone: string, now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}

/** "2026-11-14" + n days, calendar arithmetic without time zones. */
export function addDays(day: string, n: number): string {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

export function isIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(`${value}T00:00:00Z`));
}

/**
 * Technicians for filters. Dispatchers cannot read the admin technician list, so the names
 * come from this week's schedule, which lists every technician of the org.
 */
export function useTechnicianOptions(orgId: string | null, timeZone: string) {
  return useQuery({
    queryKey: queryKeys.technicianOptions(orgId ?? ""),
    queryFn: async ({ signal }) => {
      const data = await apiFetch<ScheduleOut>("/schedule", {
        orgId,
        signal,
        query: { date: todayInZone(timeZone), view: "week" },
      });
      return data.technicians
        .map((t) => ({ id: t.technician_id, name: t.full_name, isActive: t.is_active }))
        .sort((a, b) => a.name.localeCompare(b.name));
    },
    enabled: Boolean(orgId),
    staleTime: 5 * 60_000,
  });
}

export const ASSET_STATUS_LABELS: Record<AssetStatus, string> = {
  ACTIVE: "Active",
  OUT_OF_SERVICE: "Out of service",
  RETIRED: "Retired",
};

export const CONFLICT_LABELS: Record<string, string> = {
  TIME_OFF: "Time off",
  OUTSIDE_AVAILABILITY: "Outside working hours",
  TECHNICIAN_INACTIVE: "Technician disabled",
  OVERLAP: "Overlaps another visit",
};

export function PageTitle({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold tracking-tight">{children}</h1>
      {actions}
    </div>
  );
}
