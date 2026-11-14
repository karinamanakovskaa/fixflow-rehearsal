"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle } from "@/components/ui/card";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from "@/components/ui/dialog";
import { Field, fieldDescribedBy, Textarea } from "@/components/ui/form-controls";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { REASON_MAX, reasonSchema } from "@/lib/schemas";
import type { Estimate, Page } from "@/lib/types";
import { newCommandId } from "@/lib/utils";

const ESTIMATE_STATUS_TEXT: Record<string, string> = {
  DRAFT: "Draft",
  AWAITING_APPROVAL: "Waiting for your decision",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  SUPERSEDED: "Replaced by a newer version",
};

interface Props {
  orgId: string;
  requestId: string;
  canDecide: boolean;
  timeZone: string;
}

/** EST-03/WEB-02: estimate versions; amounts are the server's `*_display` texts (KGS). */
export function EstimatePanel({ orgId, requestId, canDecide, timeZone }: Props) {
  const queryClient = useQueryClient();
  const { data, isError, error } = useQuery({
    queryKey: queryKeys.estimates(orgId, requestId),
    queryFn: ({ signal }) =>
      apiFetch<Page<Estimate>>(`/requests/${requestId}/estimates`, { orgId, signal, query: { limit: 20 } }),
  });
  const [approveOpen, setApproveOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | undefined>();
  // One key per decision attempt: a retry after a network error cannot decide twice.
  const [commandId, setCommandId] = useState(newCommandId);

  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, requestId) });
  const decide = useMutation({
    mutationFn: (input: { estimateId: string; approve: boolean; reason?: string }) =>
      apiFetch<Estimate>(`/estimates/${input.estimateId}/${input.approve ? "approve" : "reject"}`, {
        method: "POST",
        orgId,
        idempotencyKey: commandId,
        body: input.approve ? {} : { reason: input.reason },
      }),
    onSuccess: (est) => {
      toast.success(est.status === "APPROVED" ? "Estimate approved" : "Estimate rejected");
      setApproveOpen(false);
      setRejectOpen(false);
      setReason("");
      setCommandId(newCommandId());
    },
    onError: (err) => {
      toast.error(messageFor(err));
    },
    onSettled: () => void refresh(),
  });

  if (isError) {
    return (
      <Card role="alert">
        <CardTitle>Estimate</CardTitle>
        <p className="text-sm">{messageFor(error)}</p>
      </Card>
    );
  }
  const versions = data?.items ?? [];
  if (versions.length === 0) return null;
  const current = versions.find((v) => v.status !== "SUPERSEDED") ?? versions[0];
  const older = versions.filter((v) => v.id !== current.id);
  const waiting = current.status === "AWAITING_APPROVAL";

  return (
    <Card aria-labelledby="estimate-title">
      <CardTitle id="estimate-title">Estimate (version {current.version})</CardTitle>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Badge className={waiting ? "border-amber-400 bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-100" : ""}>
          {ESTIMATE_STATUS_TEXT[current.status]}
        </Badge>
        {current.decided_at ? (
          <span className="text-xs text-muted-foreground">
            {current.decided_by_name ?? "Customer"}, {formatDateTime(current.decided_at, timeZone)}
          </span>
        ) : null}
      </div>
      <EstimateTable estimate={current} />
      {current.rejection_reason ? (
        <p className="mt-2 text-sm">Reason for rejection: {current.rejection_reason}</p>
      ) : null}

      {canDecide && waiting ? (
        <div className="mt-4 flex flex-wrap gap-2">
          <p className="w-full text-sm text-muted-foreground">
            Work starts only after you approve. While the estimate waits, the deadline clock is paused.
          </p>
          <AlertDialog open={approveOpen} onOpenChange={setApproveOpen}>
            <Button onClick={() => setApproveOpen(true)}>Approve {current.total_display}</Button>
            <AlertDialogContent>
              <AlertDialogTitle>Approve the estimate?</AlertDialogTitle>
              <AlertDialogDescription>
                You agree to pay {current.total_display} for this work (version {current.version}).
              </AlertDialogDescription>
              <DialogFooter>
                <AlertDialogCancel disabled={decide.isPending}>Back</AlertDialogCancel>
                <AlertDialogAction
                  disabled={decide.isPending}
                  onClick={(e) => {
                    e.preventDefault();
                    decide.mutate({ estimateId: current.id, approve: true });
                  }}
                >
                  {decide.isPending ? "Sending…" : "Approve"}
                </AlertDialogAction>
              </DialogFooter>
            </AlertDialogContent>
          </AlertDialog>
          <Button variant="outline" onClick={() => setRejectOpen(true)}>
            Reject
          </Button>
          <Dialog open={rejectOpen} onOpenChange={(o) => !decide.isPending && setRejectOpen(o)}>
            <DialogContent>
              <DialogTitle>Reject the estimate</DialogTitle>
              <DialogDescription>Tell the dispatcher why, so they can offer another option.</DialogDescription>
              <form
                noValidate
                className="flex flex-col gap-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  const parsed = reasonSchema.safeParse(reason);
                  if (!parsed.success) {
                    setReasonError(parsed.error.issues[0].message);
                    return;
                  }
                  setReasonError(undefined);
                  decide.mutate({ estimateId: current.id, approve: false, reason: parsed.data });
                }}
              >
                <Field id="reject-reason" label="Reason" required error={reasonError}>
                  <Textarea
                    id="reject-reason"
                    rows={3}
                    maxLength={REASON_MAX}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    aria-invalid={Boolean(reasonError)}
                    aria-describedby={fieldDescribedBy("reject-reason", reasonError)}
                  />
                </Field>
                <DialogFooter>
                  <Button type="button" variant="outline" onClick={() => setRejectOpen(false)} disabled={decide.isPending}>
                    Back
                  </Button>
                  <Button type="submit" variant="destructive" disabled={decide.isPending}>
                    {decide.isPending ? "Sending…" : "Reject estimate"}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
      ) : null}

      {older.length > 0 ? (
        <details className="mt-4">
          <summary className="cursor-pointer text-sm font-medium">Earlier versions ({older.length})</summary>
          <ul className="mt-2 flex flex-col gap-3">
            {older.map((v) => (
              <li key={v.id} className="rounded-md border p-3">
                <p className="mb-2 text-sm">
                  Version {v.version}: {ESTIMATE_STATUS_TEXT[v.status]} · total {v.total_display}
                  {v.rejection_reason ? ` · reason: ${v.rejection_reason}` : ""}
                </p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Card>
  );
}

export function EstimateTable({ estimate }: { estimate: Estimate }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Estimate lines</caption>
        <thead>
          <tr className="border-b text-left">
            <th scope="col" className="py-1 pr-2 font-medium">Item</th>
            <th scope="col" className="py-1 pr-2 text-right font-medium">Qty</th>
            <th scope="col" className="py-1 pr-2 text-right font-medium">Price</th>
            <th scope="col" className="py-1 text-right font-medium">Sum</th>
          </tr>
        </thead>
        <tbody>
          <tr className="border-b">
            <td className="py-1 pr-2">
              Labor, {estimate.labor_minutes} min ({estimate.labor_rate_display} per hour)
            </td>
            <td className="py-1 pr-2 text-right">—</td>
            <td className="py-1 pr-2 text-right">—</td>
            <td className="py-1 text-right whitespace-nowrap">{estimate.labor_total_display}</td>
          </tr>
          {estimate.lines.map((line) => (
            <tr key={line.id} className="border-b">
              <td className="py-1 pr-2">{line.description}</td>
              <td className="py-1 pr-2 text-right">{line.quantity}</td>
              <td className="py-1 pr-2 text-right whitespace-nowrap">{line.unit_price_display}</td>
              <td className="py-1 text-right whitespace-nowrap">{line.line_total_display}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={3} className="py-1 pr-2 text-right font-medium">
              Materials
            </th>
            <td className="py-1 text-right whitespace-nowrap">{estimate.materials_total_display}</td>
          </tr>
          <tr>
            <th scope="row" colSpan={3} className="py-1 pr-2 text-right font-semibold">
              Total
            </th>
            <td className="py-1 text-right font-semibold whitespace-nowrap">{estimate.total_display}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
