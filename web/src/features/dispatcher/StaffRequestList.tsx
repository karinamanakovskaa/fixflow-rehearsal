"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Inbox, SearchX, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import { PriorityBadge, SlaBadge, StatusBadge } from "@/components/StatusBadge";
import { VisitResponseBadge } from "@/components/VisitResponseBadge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/form-controls";
import { useUrlState } from "@/hooks/useUrlState";
import { apiFetch } from "@/lib/api";
import { formatDateTime, plural, PRIORITY_LABELS, STATUS_LABELS } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { Category, Page, PropertyOut, RequestListItem, RequestStatus } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ErrorCard, PageTitle, Pager, useTechnicianOptions } from "./common";

export const PAGE_SIZE = 20;

export const OPEN_STATUSES: RequestStatus[] = [
  "SUBMITTED",
  "TRIAGED",
  "SCHEDULED",
  "ACCEPTED",
  "IN_PROGRESS",
  "BLOCKED",
  "REOPENED",
];
const ALL_STATUSES = Object.keys(STATUS_LABELS) as RequestStatus[];

export const SORT_OPTIONS: Record<string, string> = {
  sla_due_at: "Nearest SLA deadline first",
  "-created_at": "Newest first",
  created_at: "Oldest first",
  "-priority": "Highest priority first",
  "-updated_at": "Recently changed first",
};
export const DEFAULT_SORT = "sla_due_at";

const SLA_OPTIONS: Record<string, { label: string; values: string[] }> = {
  attention: { label: "At risk or overdue", values: ["AT_RISK", "OVERDUE"] },
  ON_TRACK: { label: "On track", values: ["ON_TRACK"] },
  AT_RISK: { label: "At risk", values: ["AT_RISK"] },
  OVERDUE: { label: "Overdue", values: ["OVERDUE"] },
};

// Phase 14: the customer's answer to the planned visit (server filter `visit_response`).
export const VISIT_RESPONSE_OPTIONS: Record<string, string> = {
  CANNOT_ATTEND: "Asks to reschedule",
  CONFIRMED: "Customer confirmed",
  NONE: "No answer yet",
};

function sameSet(a: string[], b: string[]) {
  return a.length === b.length && a.every((v) => b.includes(v));
}

/** REQ-04/WEB-03: every request of the org with server-side search, filters, sorting, paging. */
export function StaffRequestList() {
  const { orgId, membership } = useSession();
  const timeZone = membership?.timezone ?? "UTC";
  const url = useUrlState();

  const q = url.get("q");
  const statuses = url.getAll("status");
  const slaStatuses = url.getAll("sla_status");
  const priority = url.get("priority");
  const categoryId = url.get("category_id");
  const propertyId = url.get("property_id");
  const technicianId = url.get("technician_id");
  const visitResponse = VISIT_RESPONSE_OPTIONS[url.get("visit_response")] ? url.get("visit_response") : "";
  const sort = SORT_OPTIONS[url.get("sort")] ? url.get("sort") : DEFAULT_SORT;
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const [search, setSearch] = useState(q);

  const params = {
    q: q || undefined,
    status: statuses.length ? statuses : undefined,
    sla_status: slaStatuses.length ? slaStatuses : undefined,
    priority: priority || undefined,
    category_id: categoryId || undefined,
    property_id: propertyId || undefined,
    technician_id: technicianId || undefined,
    visit_response: visitResponse || undefined,
    sort,
    limit: PAGE_SIZE,
    offset,
  };
  const list = useQuery({
    queryKey: queryKeys.requestList(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<Page<RequestListItem>>("/requests", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });
  const categories = useQuery({
    queryKey: queryKeys.categories(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<Page<Category>>("/categories", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId),
  });
  const properties = useQuery({
    queryKey: queryKeys.propertyList(orgId ?? "", { limit: 100 }),
    queryFn: ({ signal }) => apiFetch<Page<PropertyOut>>("/properties", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId),
  });
  const technicians = useTechnicianOptions(orgId, timeZone);

  const statusValue =
    statuses.length === 0 ? "" : sameSet(statuses, OPEN_STATUSES) ? "open" : statuses.length === 1 ? statuses[0] : "custom";
  const slaValue =
    slaStatuses.length === 0
      ? ""
      : (Object.entries(SLA_OPTIONS).find(([, o]) => sameSet(o.values, slaStatuses))?.[0] ?? "custom");
  const filtered =
    Boolean(q) || statuses.length > 0 || slaStatuses.length > 0 || Boolean(priority || categoryId || propertyId || technicianId || visitResponse);

  const data = list.data;
  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Requests</PageTitle>

      <form
        role="search"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          url.set({ q: search.trim() });
        }}
      >
        <div className="flex min-w-56 flex-1 flex-col gap-1">
          <Label htmlFor="staff-search">Search by number, title or address</Label>
          <Input id="staff-search" value={search} maxLength={100} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      <fieldset className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Filters">
        <FilterSelect
          id="f-status"
          label="Status"
          value={statusValue}
          onChange={(v) => url.set({ status: v === "open" ? OPEN_STATUSES : v ? [v] : null })}
        >
          <option value="">Any status</option>
          <option value="open">All open</option>
          {statusValue === "custom" ? <option value="custom">Several statuses</option> : null}
          {ALL_STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABELS[s]}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          id="f-sla"
          label="SLA"
          value={slaValue}
          onChange={(v) => url.set({ sla_status: v ? (SLA_OPTIONS[v]?.values ?? null) : null })}
        >
          <option value="">Any SLA state</option>
          {slaValue === "custom" ? <option value="custom">Several states</option> : null}
          {Object.entries(SLA_OPTIONS).map(([key, o]) => (
            <option key={key} value={key}>
              {o.label}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect id="f-priority" label="Priority" value={priority} onChange={(v) => url.set({ priority: v })}>
          <option value="">Any priority</option>
          {Object.entries(PRIORITY_LABELS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect id="f-category" label="Category" value={categoryId} onChange={(v) => url.set({ category_id: v })}>
          <option value="">Any category</option>
          {categories.data?.items.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect id="f-property" label="Property" value={propertyId} onChange={(v) => url.set({ property_id: v })}>
          <option value="">Any property</option>
          {properties.data?.items.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          id="f-technician"
          label="Technician"
          value={technicianId}
          onChange={(v) => url.set({ technician_id: v })}
        >
          <option value="">Any technician</option>
          {technicians.data?.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
              {t.isActive ? "" : " (disabled)"}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          id="f-visit-response"
          label="Customer answer"
          value={visitResponse}
          onChange={(v) => url.set({ visit_response: v })}
        >
          <option value="">Any answer</option>
          {Object.entries(VISIT_RESPONSE_OPTIONS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect id="f-sort" label="Sort" value={sort} onChange={(v) => url.set({ sort: v === DEFAULT_SORT ? null : v })}>
          {Object.entries(SORT_OPTIONS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </FilterSelect>
        <div className="flex items-end">
          <Button
            type="button"
            variant="outline"
            disabled={!filtered}
            onClick={() => {
              setSearch("");
              url.clear();
            }}
          >
            <X aria-hidden="true" />
            Reset filters
          </Button>
        </div>
      </fieldset>

      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}

      {list.isPending ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading requests">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
      ) : null}

      {data ? (
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {plural(data.total, "request")}
          {filtered ? " match the filters" : ""}
        </p>
      ) : null}

      {data && data.items.length === 0 ? (
        <EmptyState
          icon={filtered ? SearchX : Inbox}
          title={filtered ? "No requests match the filters." : "There are no requests yet."}
          hint={filtered ? "Change or reset the filters to see more." : "New customer requests appear here."}
          action={
            filtered ? (
              <Button
                variant="outline"
                onClick={() => {
                  setSearch("");
                  url.clear();
                }}
              >
                Show all requests
              </Button>
            ) : undefined
          }
        />
      ) : null}

      {data && data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-busy={list.isFetching} aria-label="Request list">
          {data.items.map((r) => (
            <li key={r.id}>
              <Link
                href={`/requests/${r.id}`}
                className="flex flex-col gap-2 rounded-lg border bg-card p-4 hover:bg-accent md:flex-row md:items-center md:justify-between"
              >
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="font-medium break-words">{r.title}</span>
                  <span className="text-sm text-muted-foreground">
                    #{r.id.slice(0, 8)} · {r.property.name}, {r.property.address} · {r.category.name}
                    {r.asset ? ` · ${r.asset.name} (${r.asset.code})` : ""}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    Created {formatDateTime(r.created_at, timeZone)} ·{" "}
                    {r.technician_name ? `Technician: ${r.technician_name}` : "No technician"}
                    {r.duplicate_of_id ? " · Duplicate" : ""}
                  </span>
                  {r.visit_response ? (
                    <VisitResponseBadge answer={r.visit_response} timeZone={timeZone} className="w-fit" />
                  ) : null}
                </div>
                <div className="flex flex-col gap-1.5 md:items-end">
                  <div className="flex flex-wrap gap-1.5 md:justify-end">
                    <StatusBadge status={r.status} />
                    <PriorityBadge priority={r.priority} />
                    {!["CLOSED", "CANCELED", "COMPLETED"].includes(r.status) ? <SlaBadge status={r.sla_status} /> : null}
                  </div>
                  {!["CLOSED", "CANCELED", "COMPLETED"].includes(r.status) ? (
                    <span className="text-xs text-muted-foreground">
                      {r.sla_due_at ? `Due ${formatDateTime(r.sla_due_at, timeZone)}` : "SLA clock paused"}
                    </span>
                  ) : null}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}

      {data ? (
        <Pager total={data.total} limit={PAGE_SIZE} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} />
      ) : null}
    </div>
  );
}

export function FilterSelect({
  id,
  label,
  value,
  onChange,
  children,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1">
      <Label htmlFor={id}>{label}</Label>
      <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
      </Select>
    </div>
  );
}
