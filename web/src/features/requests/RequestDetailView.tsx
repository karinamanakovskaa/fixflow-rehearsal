"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { toast } from "sonner";

import { PriorityBadge, SlaBadge, StatusBadge } from "@/components/StatusBadge";
import { VisitResponseBadge } from "@/components/VisitResponseBadge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle, Skeleton } from "@/components/ui/card";
import { ApiError, apiFetch, fileUrl } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import {
  formatDateTime,
  formatTimeRange,
  formatVisitWindow,
  formatWorkingDuration,
  plural,
  STATUS_LABELS,
} from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { AssignmentPanel } from "@/features/dispatcher/AssignmentPanel";
import { invalidateRequestViews, isStaff } from "@/features/dispatcher/common";
import { StaffEstimates } from "@/features/dispatcher/StaffEstimates";
import { TriagePanel } from "@/features/dispatcher/TriagePanel";
import type { Category, Page, RequestDetail, TimelineEntry } from "@/lib/types";
import { useSession } from "@/providers/session";

import { EstimatePanel } from "./EstimatePanel";
import { Messages } from "./Messages";
import { RequestActions, type RatingInput, type TransitionInput } from "./RequestActions";
import { VisitResponsePanel } from "./VisitResponsePanel";

/** REQ-05/WEB-02: everything about one request and what the current user may do. */
export function RequestDetailView() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const { orgId, membership } = useSession();
  const queryClient = useQueryClient();
  const timeZone = membership?.timezone ?? "UTC";
  const isCustomer = membership?.role === "CUSTOMER";
  const key = queryKeys.request(orgId ?? "", id);

  const { data: req, isPending, isError, error, refetch } = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiFetch<RequestDetail>(`/requests/${id}`, { orgId, signal }),
    enabled: Boolean(orgId && id),
  });
  const staff = isStaff(membership?.role);
  // Default visit length of the category (for the assignment form).
  const categories = useQuery({
    queryKey: queryKeys.categories(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<Page<Category>>("/categories", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId) && staff,
  });

  if (isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading the request">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-40" />
      </div>
    );
  }
  if (isError) {
    const notFound = error instanceof ApiError && error.status === 404;
    return (
      <Card role="alert">
        <CardTitle>{notFound ? "Request not found" : "Cannot load the request"}</CardTitle>
        <p className="mb-4 text-sm">{messageFor(error)}</p>
        <div className="flex gap-2">
          {!notFound ? <Button onClick={() => void refetch()}>Try again</Button> : null}
          <Button variant="outline" asChild>
            <Link href="/requests">Back to the list</Link>
          </Button>
        </div>
      </Card>
    );
  }

  const afterChange = (fresh: RequestDetail) => {
    queryClient.setQueryData(key, fresh);
    if (staff && orgId) invalidateRequestViews(queryClient, orgId);
    else void queryClient.invalidateQueries({ queryKey: queryKeys.requests(orgId ?? "") });
  };
  const onTransition = async (input: TransitionInput) => {
    try {
      const fresh = await apiFetch<RequestDetail>(`/requests/${id}/transitions`, {
        method: "POST",
        orgId,
        body: { ...input, expected_status: req.status },
      });
      afterChange(fresh);
      toast.success(`Status: ${STATUS_LABELS[fresh.status]}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) void refetch(); // show the real state
      throw err;
    }
  };
  const onRate = async (input: RatingInput) => {
    const fresh = await apiFetch<RequestDetail>(`/requests/${id}/feedback`, {
      method: "POST",
      orgId,
      body: input,
    });
    afterChange(fresh);
    toast.success("Thank you for the rating");
  };

  const can = (name: string) => req.allowed_actions.some((a) => a.action === name);
  const visit = req.current_assignment;
  const lastVisit = visit ? null : (req.last_visit ?? null);
  const photos = req.attachments.filter((f) => f.kind !== "NOTE");

  return (
    <article className="flex flex-col gap-4" aria-labelledby="request-title">
      <Link href="/requests" className="inline-flex w-fit items-center gap-1 text-sm text-primary underline-offset-4 hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" />
        All requests
      </Link>
      <header className="flex flex-col gap-2">
        <h1 id="request-title" className="text-2xl font-semibold tracking-tight break-words">
          {req.title}
        </h1>
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge status={req.status} />
          <PriorityBadge priority={req.priority} />
          <SlaBadge status={req.sla.status} sla={req.sla} />
          <span className="text-xs text-muted-foreground">#{req.id.slice(0, 8)}</span>
        </div>
      </header>

      <RequestActions
        allowedActions={req.allowed_actions}
        isCustomer={isCustomer}
        onTransition={onTransition}
        onRate={onRate}
        hiddenTargets={staff && visit ? ["TRIAGED"] : []}
      />

      {isCustomer && orgId ? (
        <VisitResponsePanel
          orgId={orgId}
          request={req}
          canRespond={can("respond_visit")}
          timeZone={timeZone}
          onChanged={afterChange}
        />
      ) : null}

      {staff && orgId ? (
        <>
          <TriagePanel
            orgId={orgId}
            request={req}
            canTriage={can("triage")}
            canMarkDuplicate={can("mark_duplicate")}
            canAddNote={can("add_triage_note")}
            onChanged={afterChange}
          />
          {can("assign") || can("reschedule") ? (
            <AssignmentPanel
              key={`${req.status}-${visit?.id ?? "none"}`}
              orgId={orgId}
              request={req}
              timeZone={timeZone}
              mode={can("assign") ? "assign" : "reschedule"}
              unassignAction={
                visit
                  ? (req.allowed_actions.find((a) => a.action === "transition" && a.to_status === "TRIAGED") ?? null)
                  : null
              }
              defaultDurationMinutes={categories.data?.items.find((c) => c.id === req.category.id)?.default_duration_minutes ?? 60}
              onChanged={afterChange}
              onUnassign={(reason) => onTransition({ to_status: "TRIAGED", reason })}
            />
          ) : null}
        </>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <Card>
            <CardTitle>Details</CardTitle>
            <p className="mb-4 text-sm whitespace-pre-wrap">{req.description}</p>
            <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[max-content_1fr]">
              <dt className="text-muted-foreground">Property</dt>
              <dd>
                {staff ? (
                  <Link href={`/properties/${req.property.id}`} className="text-primary underline underline-offset-4">
                    {req.property.name}
                  </Link>
                ) : (
                  req.property.name
                )}
                , {req.property.address}
                {staff && req.property.access_instructions ? (
                  <span className="block text-xs text-muted-foreground">Access: {req.property.access_instructions}</span>
                ) : null}
              </dd>
              <dt className="text-muted-foreground">Equipment</dt>
              <dd>
                {req.asset ? (
                  staff ? (
                    <Link href={`/assets/${req.asset.id}`} className="text-primary underline underline-offset-4">
                      {req.asset.name} ({req.asset.code})
                    </Link>
                  ) : (
                    `${req.asset.name} (${req.asset.code})`
                  )
                ) : (
                  "—"
                )}
              </dd>
              <dt className="text-muted-foreground">Category</dt>
              <dd>{req.category.name}</dd>
              <dt className="text-muted-foreground">Preferred time</dt>
              <dd>
                {req.preferred_start_at
                  ? `${formatDateTime(req.preferred_start_at, timeZone)}${req.preferred_end_at ? ` – ${formatDateTime(req.preferred_end_at, timeZone)}` : ""}`
                  : "Any time"}
              </dd>
              <dt className="text-muted-foreground">Technician visit</dt>
              <dd>
                {visit
                  ? `${visit.technician_name}, ${formatTimeRange(visit.start_at, visit.end_at, timeZone)}`
                  : lastVisit
                    ? `${lastVisit.technician_name}, ${formatTimeRange(lastVisit.start_at, lastVisit.end_at, timeZone)} · Completed`
                    : "Not scheduled yet"}
                {!isCustomer && visit?.customer_response ? (
                  <span className="mt-1 flex flex-col items-start gap-1">
                    <VisitResponseBadge answer={visit.customer_response} timeZone={timeZone} />
                    {visit.customer_response.comment ? (
                      <span className="text-xs text-muted-foreground">“{visit.customer_response.comment}”</span>
                    ) : null}
                  </span>
                ) : null}
              </dd>
              <dt className="text-muted-foreground">Created</dt>
              <dd>
                {formatDateTime(req.created_at, timeZone)}
                {req.author ? ` by ${req.author.name}` : ""}
              </dd>
              {req.duplicate_of ? (
                <>
                  <dt className="text-muted-foreground">Duplicate of</dt>
                  <dd>
                    <Link href={`/requests/${req.duplicate_of.id}`} className="text-primary underline">
                      {req.duplicate_of.name}
                    </Link>
                  </dd>
                </>
              ) : null}
              {req.feedback ? (
                <>
                  <dt className="text-muted-foreground">{staff ? "Customer rating" : "Your rating"}</dt>
                  <dd>
                    {req.feedback.rating} of 5{req.feedback.comment ? ` — “${req.feedback.comment}”` : ""}
                  </dd>
                </>
              ) : null}
            </dl>
          </Card>

          {photos.length > 0 ? (
            <Card>
              <CardTitle>Photos</CardTitle>
              <ul className="flex flex-wrap gap-3">
                {photos.map((f) => (
                  <li key={f.id} className="flex flex-col gap-1">
                    <a href={fileUrl(f.content_url, req.organization.id)} target="_blank" rel="noreferrer">
                      {/* eslint-disable-next-line @next/next/no-img-element -- authorized API image */}
                      <img
                        src={fileUrl(f.content_url, req.organization.id)}
                        alt={`${f.kind === "EVIDENCE" ? "Photo of the work" : "Photo of the problem"}: ${f.original_name}`}
                        className="size-32 rounded-md border object-cover"
                        loading="lazy"
                      />
                    </a>
                    <span className="text-xs text-muted-foreground">
                      {f.kind === "EVIDENCE" ? "Work result" : "Problem"}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          {orgId && staff ? <StaffEstimates orgId={orgId} request={req} timeZone={timeZone} /> : null}
          {orgId && !staff ? (
            <EstimatePanel orgId={orgId} requestId={req.id} canDecide={can("decide_estimate")} timeZone={timeZone} />
          ) : null}

          {orgId ? (
            <Messages
              orgId={orgId}
              requestId={req.id}
              canWrite={can("add_note")}
              isCustomer={isCustomer}
              timeZone={timeZone}
            />
          ) : null}
        </div>

        <div className="flex flex-col gap-4">
          <SlaCard req={req} timeZone={timeZone} />
          <Timeline entries={req.timeline} timeZone={timeZone} />
        </div>
      </div>
    </article>
  );
}

function SlaCard({ req, timeZone }: { req: RequestDetail; timeZone: string }) {
  const { sla } = req;
  return (
    <Card aria-labelledby="sla-title">
      <CardTitle id="sla-title">Deadline (SLA)</CardTitle>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="text-muted-foreground">State</dt>
        <dd>
          <SlaBadge status={sla.status} sla={sla} />
        </dd>
        <dt className="text-muted-foreground">Due</dt>
        <dd>{sla.paused ? "Paused while the estimate waits" : formatDateTime(sla.due_at, timeZone)}</dd>
        {!sla.final ? (
          <>
            <dt className="text-muted-foreground">Left</dt>
            <dd>{formatWorkingDuration(sla.remaining_seconds)} of working time</dd>
          </>
        ) : null}
        <dt className="text-muted-foreground">Budget</dt>
        <dd>{plural(Math.round(sla.budget_seconds / 3600), "working hour")}</dd>
      </dl>
      <p className="mt-2 text-xs text-muted-foreground">Times in {timeZone}; only working hours count.</p>
    </Card>
  );
}

const KIND_TEXT: Record<string, string> = {
  CREATED: "Created",
  STATUS_CHANGED: "Status",
  NOTE: "Message",
  ASSIGNED: "Visit planned",
  FEEDBACK: "Rating",
  FILE_ADDED: "Photo",
  PRIORITY_CHANGED: "Priority",
  CATEGORY_CHANGED: "Category",
  TRIAGE_UPDATED: "Triage",
  VISIT_CONFIRMED: "Visit confirmed",
  VISIT_RESCHEDULE_ASKED: "Reschedule asked",
};

function Timeline({ entries, timeZone }: { entries: TimelineEntry[]; timeZone: string }) {
  return (
    <Card aria-labelledby="timeline-title">
      <CardTitle id="timeline-title">History</CardTitle>
      <ol className="flex flex-col gap-3 border-l pl-4">
        {[...entries].reverse().map((e, i) => {
          const d = e.details;
          const extra = [d.reason, d.note, d.comment].filter((v): v is string => typeof v === "string" && v.length > 0);
          const summary =
            e.kind === "STATUS_CHANGED" && typeof d.to_status === "string"
              ? `Status: ${STATUS_LABELS[d.to_status] ?? d.to_status}`
              : e.kind === "VISIT_RESCHEDULE_ASKED" && typeof d.window_start_at === "string" && typeof d.window_end_at === "string"
                ? `Asked to reschedule: ${formatVisitWindow(d.window_start_at, d.window_end_at, timeZone)}`
                : e.summary;
          return (
            <li key={`${e.at}-${i}`} className="text-sm">
              <p className="text-xs text-muted-foreground">
                {formatDateTime(e.at, timeZone)}
                {e.actor_name ? ` · ${e.actor_name}` : ""} · {KIND_TEXT[e.kind] ?? e.kind.toLowerCase()}
              </p>
              <p>{summary}</p>
              {extra.map((t) => (
                <p key={t} className="text-muted-foreground whitespace-pre-wrap">
                  “{t}”
                </p>
              ))}
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
