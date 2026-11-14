"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BellRing, CheckCircle2 } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/EmptyState";
import { PriorityBadge, StatusBadge } from "@/components/StatusBadge";
import { Skeleton } from "@/components/ui/card";
import { useUrlState } from "@/hooks/useUrlState";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { OverdueItem, Page } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ErrorCard, PageTitle, Pager } from "./common";

const LIMIT = 20;

/** Wall-clock time since the deadline ("3 d 4 h"); the SLA itself counts working time. */
export function overdueFor(dueIso: string, now: Date = new Date()): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - Date.parse(dueIso)) / 60_000));
  const d = Math.floor(minutes / 1440);
  const h = Math.floor((minutes % 1440) / 60);
  const m = minutes % 60;
  if (d > 0) return `${d} d ${h} h`;
  if (h > 0) return `${h} h ${m} min`;
  return `${m} min`;
}

/** SLA-06: open requests past their deadline, oldest deadline first, with the escalation. */
export function OverdueQueue() {
  const { orgId, membership } = useSession();
  const timeZone = membership?.timezone ?? "UTC";
  const url = useUrlState();
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const params = { limit: LIMIT, offset };
  const { data, isPending, isError, error, refetch } = useQuery({
    queryKey: queryKeys.overdue(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<Page<OverdueItem>>("/sla/overdue", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Overdue queue</PageTitle>
      <p className="text-sm text-muted-foreground">
        Open requests whose SLA deadline has passed, oldest deadline first. The scheduler sends one escalation per
        request to dispatchers and admins.
      </p>
      {isError ? <ErrorCard error={error} onRetry={() => void refetch()} /> : null}
      {isPending ? <Skeleton className="h-40" aria-label="Loading the queue" /> : null}
      {data && data.items.length === 0 ? (
        <EmptyState icon={CheckCircle2} title="Nothing is overdue right now." hint="Requests that miss their SLA deadline appear here." />
      ) : null}
      {data && data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label="Overdue requests">
          {data.items.map((r) => (
            <li key={r.id}>
              <Link
                href={`/requests/${r.id}`}
                className="flex flex-col gap-2 rounded-lg border border-red-300 bg-card p-4 hover:bg-accent md:flex-row md:items-center md:justify-between"
              >
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="font-medium break-words">{r.title}</span>
                  <span className="text-sm text-muted-foreground">
                    #{r.id.slice(0, 8)} · {r.property_name} · {r.technician_name ? `Technician: ${r.technician_name}` : "No technician"}
                  </span>
                  <span className="text-sm">
                    Due {formatDateTime(r.due_at, timeZone)} · <strong>overdue for {overdueFor(r.due_at)}</strong>
                    {r.paused ? " · clock paused" : ""}
                  </span>
                </div>
                <div className="flex flex-col gap-1.5 md:items-end">
                  <div className="flex flex-wrap gap-1.5">
                    <StatusBadge status={r.status} />
                    <PriorityBadge priority={r.priority} />
                  </div>
                  <span className="flex items-center gap-1 text-xs text-muted-foreground">
                    <BellRing className="size-3.5" aria-hidden="true" />
                    {r.escalated_at ? `Escalated ${formatDateTime(r.escalated_at, timeZone)}` : "Not escalated yet (next SLA scan)"}
                  </span>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
      {data ? <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} /> : null}
    </div>
  );
}
