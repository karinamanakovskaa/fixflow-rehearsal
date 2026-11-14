"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Card, Skeleton } from "@/components/ui/card";
import { DateField } from "@/components/ui/date-field";
import { Label, Select } from "@/components/ui/form-controls";
import { ErrorCard, isIsoDate, PageTitle, Pager } from "@/features/dispatcher/common";
import { useUrlState } from "@/hooks/useUrlState";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { AuditEvent, AuditFacets, Member, Page } from "@/lib/types";
import { useSession } from "@/providers/session";

const LIMIT = 20;

/** ORG-05: the immutable audit feed of the organization, newest first, with filters in the URL. */
export function AuditPage() {
  const { orgId, membership } = useSession();
  const url = useUrlState();
  const actor = url.get("actor");
  const action = url.get("action");
  const objectType = url.get("object_type");
  const from = url.get("from");
  const to = url.get("to");
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const params = {
    actor_user_id: actor || undefined,
    action: action || undefined,
    object_type: objectType || undefined,
    date_from: isIsoDate(from) ? from : undefined,
    date_to: isIsoDate(to) ? to : undefined,
    limit: LIMIT,
    offset,
  };
  const periodProblem = params.date_from && params.date_to && params.date_from > params.date_to;
  const feed = useQuery({
    queryKey: queryKeys.audit(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<Page<AuditEvent>>("/audit-events", { orgId, signal, query: params }),
    enabled: Boolean(orgId) && !periodProblem,
    placeholderData: keepPreviousData,
  });
  const facets = useQuery({
    queryKey: queryKeys.auditFacets(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<AuditFacets>("/audit-events/facets", { orgId, signal }),
    enabled: Boolean(orgId),
  });
  const members = useQuery({
    queryKey: queryKeys.memberList(orgId ?? "", { limit: 100, purpose: "audit-actors" }),
    queryFn: ({ signal }) => apiFetch<Page<Member>>("/admin/members", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId),
  });
  if (!orgId || !membership) return null;
  const timeZone = membership.timezone;

  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Audit log</PageTitle>
      <p className="text-sm text-muted-foreground">
        Every admin change, status transition, estimate decision, failed sign-in and session revocation. Entries cannot be edited or
        deleted. Times are in {timeZone}.
      </p>
      <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Filters">
        <div className="flex flex-col gap-1">
          <Label htmlFor="audit-actor">Who</Label>
          <Select id="audit-actor" className="w-52" value={actor} onChange={(e) => url.set({ actor: e.target.value })}>
            <option value="">Anyone</option>
            {members.data?.items.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.full_name}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="audit-action">Action</Label>
          <Select id="audit-action" className="w-56" value={action} onChange={(e) => url.set({ action: e.target.value })}>
            <option value="">Any action</option>
            {facets.data?.actions.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="audit-object">Object type</Label>
          <Select id="audit-object" className="w-48" value={objectType} onChange={(e) => url.set({ object_type: e.target.value })}>
            <option value="">Any object</option>
            {facets.data?.object_types.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="audit-from">From</Label>
          <DateField
            id="audit-from"
            className="w-40"
            value={from}
            onChange={(v, text) => {
              if (v || !text) url.set({ from: v });
            }}
          />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="audit-to">To</Label>
          <DateField
            id="audit-to"
            className="w-40"
            value={to}
            invalid={Boolean(periodProblem)}
            describedBy={periodProblem ? "audit-to-error" : undefined}
            onChange={(v, text) => {
              if (v || !text) url.set({ to: v });
            }}
          />
        </div>
        <Button variant="outline" onClick={() => url.clear()}>
          Clear filters
        </Button>
      </div>
      {periodProblem ? (
        <p id="audit-to-error" role="alert" className="text-sm text-destructive">
          The “To” date must not be before the “From” date.
        </p>
      ) : null}
      {feed.isError ? <ErrorCard error={feed.error} onRetry={() => void feed.refetch()} /> : null}
      {feed.isPending && !periodProblem ? <Skeleton className="h-60" /> : null}
      {feed.data && feed.data.items.length === 0 ? (
        <Card>
          <p className="text-sm">No entries match these filters.</p>
        </Card>
      ) : null}
      {feed.data && feed.data.items.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-lg border bg-card" aria-label="Audit entries">
          {feed.data.items.map((e) => (
            <li key={e.id} className="flex flex-col gap-1 p-3 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span>
                  <strong className="font-mono">{e.action}</strong> · {e.object_type}
                  {e.object_id ? <span className="font-mono text-muted-foreground"> {e.object_id}</span> : null}
                </span>
                <time dateTime={e.created_at} className="text-muted-foreground">
                  {formatDateTime(e.created_at, timeZone)}
                </time>
              </div>
              <span className="text-muted-foreground">
                By {e.actor_name ?? (e.actor_user_id ? "Unknown user" : "System")}
                {e.ip ? ` · IP ${e.ip}` : ""}
                {e.request_id ? ` · request ${e.request_id}` : ""}
              </span>
              {e.before || e.after ? (
                <details>
                  <summary className="cursor-pointer text-primary">Show changes</summary>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    <div>
                      <p className="text-xs font-semibold uppercase">Before</p>
                      <pre className="overflow-x-auto rounded bg-muted p-2 text-xs">{e.before ? JSON.stringify(e.before, null, 2) : "—"}</pre>
                    </div>
                    <div>
                      <p className="text-xs font-semibold uppercase">After</p>
                      <pre className="overflow-x-auto rounded bg-muted p-2 text-xs">{e.after ? JSON.stringify(e.after, null, 2) : "—"}</pre>
                    </div>
                  </div>
                </details>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {feed.data ? <Pager total={feed.data.total} limit={LIMIT} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} /> : null}
    </div>
  );
}
