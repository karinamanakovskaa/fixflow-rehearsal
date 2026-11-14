"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { PriorityBadge, StatusBadge } from "@/components/StatusBadge";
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
import { Field, fieldDescribedBy, Select, Textarea } from "@/components/ui/form-controls";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { reasonSchema } from "@/lib/schemas";
import type { AssetDetail, AssetHistoryEntry, AssetStatus, Page, RequestBrief } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ASSET_STATUS_LABELS, ErrorCard, PageTitle, Pager } from "./common";

const HISTORY_LIMIT = 20;

function formatDate(day: string) {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "2-digit", month: "short", year: "numeric" }).format(
    new Date(`${day}T00:00:00Z`),
  );
}

function RequestLine({ r, timeZone }: { r: RequestBrief; timeZone: string }) {
  return (
    <Link href={`/requests/${r.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-2 text-sm hover:bg-accent">
      <span>
        {r.title}
        <span className="block text-xs text-muted-foreground">
          created {formatDateTime(r.created_at, timeZone)}
          {r.completed_at ? ` · completed ${formatDateTime(r.completed_at, timeZone)}` : ""}
        </span>
      </span>
      <span className="flex gap-1">
        <StatusBadge status={r.status} />
        <PriorityBadge priority={r.priority} />
      </span>
    </Link>
  );
}

/** ASSET-04/05: open work, last completed and next planned service, status and history. */
export function AssetPage() {
  const { id } = useParams<{ id: string }>();
  const { orgId, membership } = useSession();
  const timeZone = membership?.timezone ?? "UTC";
  const [historyOffset, setHistoryOffset] = useState(0);
  const asset = useQuery({
    queryKey: queryKeys.asset(orgId ?? "", id),
    queryFn: ({ signal }) => apiFetch<AssetDetail>(`/assets/${id}`, { orgId, signal }),
    enabled: Boolean(orgId && id),
  });
  const historyParams = { limit: HISTORY_LIMIT, offset: historyOffset };
  const history = useQuery({
    queryKey: queryKeys.assetHistory(orgId ?? "", id, historyParams),
    queryFn: ({ signal }) =>
      apiFetch<Page<AssetHistoryEntry>>(`/assets/${id}/history`, { orgId, signal, query: historyParams }),
    enabled: Boolean(orgId && id),
    placeholderData: keepPreviousData,
  });

  if (asset.isPending) return <Skeleton className="h-48" />;
  if (asset.isError || !orgId) return <ErrorCard title="Cannot open the equipment" error={asset.error} onRetry={() => void asset.refetch()} />;
  const a = asset.data;

  return (
    <div className="flex flex-col gap-4">
      <Link
        href={`/properties/${a.property.id}`}
        className="inline-flex w-fit items-center gap-1 text-sm text-primary underline-offset-4 hover:underline"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        {a.property.name}
      </Link>
      <PageTitle>
        {a.name} ({a.code}) <Badge>{ASSET_STATUS_LABELS[a.status]}</Badge>
      </PageTitle>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <Card aria-labelledby="open-work">
            <CardTitle id="open-work">Open work</CardTitle>
            {a.open_requests.length === 0 ? (
              <p className="text-sm">No open requests.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {a.open_requests.map((r) => (
                  <li key={r.id}>
                    <RequestLine r={r} timeZone={timeZone} />
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <div className="grid gap-4 sm:grid-cols-2">
            <Card aria-labelledby="last-service">
              <CardTitle id="last-service">Last completed service</CardTitle>
              {a.last_completed ? <RequestLine r={a.last_completed} timeZone={timeZone} /> : <p className="text-sm">None yet.</p>}
            </Card>
            <Card aria-labelledby="next-service">
              <CardTitle id="next-service">Next planned service</CardTitle>
              {a.next_planned ? (
                <p className="text-sm">
                  {formatDate(a.next_planned.date)}: {a.next_planned.title}
                </p>
              ) : (
                <p className="text-sm">No maintenance plan.</p>
              )}
            </Card>
          </div>
          <Card aria-labelledby="asset-history">
            <CardTitle id="asset-history">History</CardTitle>
            {history.isError ? <p className="text-sm text-destructive">{messageFor(history.error)}</p> : null}
            {history.data && history.data.items.length === 0 ? <p className="text-sm">No events yet.</p> : null}
            {history.data && history.data.items.length > 0 ? (
              <ol className="mb-3 flex flex-col gap-3 border-l pl-4">
                {history.data.items.map((e) => (
                  <li key={e.id} className="text-sm">
                    <p className="text-xs text-muted-foreground">
                      {formatDateTime(e.occurred_at, timeZone)}
                      {e.actor_name ? ` · ${e.actor_name}` : ""} · {e.event_type.toLowerCase().replace(/_/g, " ")}
                    </p>
                    <p>{e.summary}</p>
                    {e.request_id ? (
                      <Link href={`/requests/${e.request_id}`} className="text-xs text-primary underline">
                        {e.request_title ?? "Request"}
                      </Link>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : null}
            {history.data ? (
              <Pager total={history.data.total} limit={HISTORY_LIMIT} offset={historyOffset} onChange={setHistoryOffset} />
            ) : null}
          </Card>
        </div>
        <div className="flex flex-col gap-4">
          <Card aria-labelledby="asset-details">
            <CardTitle id="asset-details">Details</CardTitle>
            <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-sm">
              <dt className="text-muted-foreground">Type</dt>
              <dd>{a.asset_type}</dd>
              <dt className="text-muted-foreground">Serial</dt>
              <dd>{a.serial_number || "—"}</dd>
              <dt className="text-muted-foreground">Installed</dt>
              <dd>{a.installed_on ? formatDate(a.installed_on) : "—"}</dd>
              <dt className="text-muted-foreground">Property</dt>
              <dd>
                {a.property.name}, {a.property.address}
              </dd>
            </dl>
            {a.notes ? <p className="mt-2 text-sm whitespace-pre-wrap">{a.notes}</p> : null}
          </Card>
          {a.status !== "RETIRED" ? <StatusForm key={a.status} orgId={orgId} asset={a} /> : (
            <Card>
              <p className="text-sm">Retired equipment keeps its history; no new maintenance plans can be created for it.</p>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function StatusForm({ orgId, asset }: { orgId: string; asset: AssetDetail }) {
  const queryClient = useQueryClient();
  const options = (["ACTIVE", "OUT_OF_SERVICE", "RETIRED"] as AssetStatus[]).filter((s) => s !== asset.status);
  const [status, setStatus] = useState<AssetStatus>(options[0]);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);
  const [confirmRetire, setConfirmRetire] = useState(false);

  const send = async () => {
    setPending(true);
    try {
      await apiFetch(`/assets/${asset.id}`, { method: "PATCH", orgId, body: { status, status_reason: reason.trim() } });
      toast.success(`Status: ${ASSET_STATUS_LABELS[status]}`);
      setReason("");
      setConfirmRetire(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.assetsAll(orgId) });
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setPending(false);
    }
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = reasonSchema.safeParse(reason);
    if (!parsed.success) {
      setError(parsed.error.issues[0].message);
      return;
    }
    setError(undefined);
    if (status === "RETIRED") setConfirmRetire(true);
    else void send();
  };

  return (
    <Card aria-labelledby="asset-status-title">
      <CardTitle id="asset-status-title">Change status</CardTitle>
      <form onSubmit={submit} noValidate className="flex flex-col gap-3">
        <Field id="asset-new-status" label="New status">
          <Select id="asset-new-status" value={status} onChange={(e) => setStatus(e.target.value as AssetStatus)}>
            {options.map((s) => (
              <option key={s} value={s}>
                {ASSET_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="asset-status-reason" label="Reason" required error={error}>
          <Textarea
            id="asset-status-reason"
            rows={2}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            aria-invalid={Boolean(error)}
            aria-describedby={fieldDescribedBy("asset-status-reason", error)}
          />
        </Field>
        <div>
          <Button type="submit" variant={status === "RETIRED" ? "destructive" : "default"} disabled={pending}>
            {pending ? "Saving…" : "Change status"}
          </Button>
        </div>
      </form>
      <AlertDialog open={confirmRetire} onOpenChange={(o) => !pending && setConfirmRetire(o)}>
        <AlertDialogContent>
          <AlertDialogTitle>Retire {asset.name}?</AlertDialogTitle>
          <AlertDialogDescription>
            Retiring is final. The history stays; no new maintenance plans can be created.
          </AlertDialogDescription>
          <DialogFooter>
            <AlertDialogCancel disabled={pending}>Back</AlertDialogCancel>
            <Button variant="destructive" disabled={pending} onClick={() => void send()}>
              {pending ? "Saving…" : "Retire"}
            </Button>
          </DialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
