"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Inbox, Plus, SearchX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import { PriorityBadge, SlaBadge, StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, Skeleton } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/form-controls";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime, formatVisitWindow } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { Page, RequestListItem } from "@/lib/types";
import { useSession } from "@/providers/session";

import { PageTitle } from "@/features/dispatcher/common";

const PAGE_SIZE = 20;

const STATUS_FILTERS: Record<string, string[] | undefined> = {
  all: undefined,
  open: ["SUBMITTED", "TRIAGED", "SCHEDULED", "ACCEPTED", "IN_PROGRESS", "BLOCKED", "REOPENED"],
  completed: ["COMPLETED"],
  done: ["CLOSED", "CANCELED"],
};

/** Customer: own requests only (the server filters, REQ-06); staff: the org's requests. */
export function RequestList() {
  const { orgId, membership } = useSession();
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const isCustomer = membership?.role === "CUSTOMER";
  const timeZone = membership?.timezone ?? "UTC";

  const params = { q, status: STATUS_FILTERS[filter], limit: PAGE_SIZE, offset };
  const { data, isPending, isError, error, isFetching, refetch } = useQuery({
    queryKey: queryKeys.requestList(orgId ?? "", params),
    queryFn: ({ signal }) =>
      apiFetch<Page<RequestListItem>>("/requests", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });

  const total = data?.total ?? 0;
  return (
    <div className="flex flex-col gap-4">
      <PageTitle
        actions={
          isCustomer ? (
            <Button asChild>
              <Link href="/requests/new">
                <Plus aria-hidden="true" />
                New request
              </Link>
            </Button>
          ) : null
        }
      >
        {isCustomer ? "My requests" : "Requests"}
      </PageTitle>

      <form
        role="search"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setOffset(0);
          setQ(search.trim());
        }}
      >
        <div className="flex w-full flex-col gap-1 sm:w-auto">
          <Label htmlFor="req-filter">Show</Label>
          <Select
            id="req-filter"
            className="w-full sm:w-44"
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value);
              setOffset(0);
            }}
          >
            <option value="all">All</option>
            <option value="open">Open</option>
            <option value="completed">Waiting for my check</option>
            <option value="done">Closed or canceled</option>
          </Select>
        </div>
        <div className="flex min-w-0 flex-1 basis-48 flex-col gap-1">
          <Label htmlFor="req-search">Search by number, title or address</Label>
          <Input id="req-search" value={search} maxLength={100} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      {isError ? (
        <Card role="alert">
          <p className="mb-3 text-sm">{messageFor(error)}</p>
          <Button variant="outline" onClick={() => void refetch()}>
            Try again
          </Button>
        </Card>
      ) : null}

      {isPending ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading requests">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
      ) : null}

      {data && data.items.length === 0 ? (
        <EmptyState
          icon={q || filter !== "all" ? SearchX : Inbox}
          title={q || filter !== "all" ? "No requests match the filter." : "You have no requests yet."}
          hint={
            q || filter !== "all"
              ? "Try another word or show all requests."
              : isCustomer
                ? "When something breaks, describe it with the New request button above."
                : undefined
          }
        />
      ) : null}

      {data && data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-busy={isFetching}>
          {data.items.map((r) => (
            <li key={r.id}>
              <Link
                href={`/requests/${r.id}`}
                className="flex flex-col gap-2 rounded-lg border bg-card p-4 hover:bg-accent sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="font-medium">{r.title}</span>
                  <span className="text-sm text-muted-foreground">
                    #{r.id.slice(0, 8)} · {r.property.name}, {r.property.address} · {r.category.name}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    Created {formatDateTime(r.created_at, timeZone)}
                    {r.technician_name ? ` · Technician: ${r.technician_name}` : ""}
                    {r.visit_start_at && r.visit_end_at ? ` · Visit: ${formatVisitWindow(r.visit_start_at, r.visit_end_at, timeZone)}` : ""}
                  </span>
                </div>
                <div className="flex flex-wrap gap-1.5 sm:justify-end">
                  <StatusBadge status={r.status} />
                  <PriorityBadge priority={r.priority} />
                  {!["CLOSED", "CANCELED"].includes(r.status) ? <SlaBadge status={r.sla_status} /> : null}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}

      {total > PAGE_SIZE ? (
        <nav aria-label="Pages" className="flex items-center justify-between gap-2">
          <Button variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </Button>
          <span className="text-sm" aria-live="polite">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <Button variant="outline" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>
            Next
          </Button>
        </nav>
      ) : null}
    </div>
  );
}
