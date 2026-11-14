"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle } from "@/components/ui/card";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { Field, fieldDescribedBy, Input, Textarea } from "@/components/ui/form-controls";
import { EstimateTable } from "@/features/requests/EstimatePanel";
import { ApiError, apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { parseSomToTyiyn, tyiynToInput } from "@/lib/money";
import { queryKeys } from "@/lib/query-keys";
import { estimateFormSchema, type EstimateFormValues, REASON_MAX, reasonSchema } from "@/lib/schemas";
import type { Estimate, EstimateIn, Page, RequestDetail } from "@/lib/types";

import { invalidateRequestViews } from "./common";

export const STAFF_ESTIMATE_STATUS: Record<string, string> = {
  DRAFT: "Draft (not sent)",
  AWAITING_APPROVAL: "Waiting for the customer",
  APPROVED: "Approved by the customer",
  REJECTED: "Rejected by the customer",
  SUPERSEDED: "Replaced or withdrawn",
};

const FINAL = ["CLOSED", "CANCELED"];

function toForm(est: Estimate | null): EstimateFormValues {
  if (!est) return { labor_minutes: "60", labor_rate: "", lines: [] };
  return {
    labor_minutes: String(est.labor_minutes),
    labor_rate: tyiynToInput(est.labor_rate_tyiyn_per_hour),
    lines: est.lines.map((l) => ({
      inventory_item_id: l.inventory_item_id,
      description: l.description,
      quantity: String(l.quantity),
      unit_price: tyiynToInput(l.unit_price_tyiyn),
    })),
  };
}

/** Form values (som as text) -> API body in integer tyiyn. The schema already checked them. */
export function toEstimateIn(values: EstimateFormValues): EstimateIn {
  return {
    labor_minutes: Number(values.labor_minutes),
    labor_rate_tyiyn_per_hour: parseSomToTyiyn(values.labor_rate) ?? 0,
    lines: values.lines.map((l) => ({
      inventory_item_id: l.inventory_item_id,
      description: l.description.trim(),
      quantity: Number(l.quantity),
      unit_price_tyiyn: parseSomToTyiyn(l.unit_price) ?? 0,
    })),
  };
}

/** EST-01/02 for staff: create, edit a draft, send, new versions, withdraw. */
export function StaffEstimates({ orgId, request, timeZone }: { orgId: string; request: RequestDetail; timeZone: string }) {
  const queryClient = useQueryClient();
  const key = queryKeys.estimates(orgId, request.id);
  const { data, isError, error, refetch } = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiFetch<Page<Estimate>>(`/requests/${request.id}/estimates`, { orgId, signal, query: { limit: 50 } }),
  });
  // `null` = closed; otherwise what the form edits: a draft, or a copy of a sent version.
  const [editor, setEditor] = useState<{ draft: Estimate | null; source: Estimate | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [withdrawOf, setWithdrawOf] = useState<Estimate | null>(null);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, request.id) });
    invalidateRequestViews(queryClient, orgId);
  };

  const run = async (label: string, call: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    try {
      await call();
      toast.success(label);
      refresh();
    } catch (err) {
      setActionError(messageFor(err));
      if (err instanceof ApiError && err.status === 409) refresh();
    } finally {
      setBusy(false);
    }
  };

  if (isError) {
    return (
      <Card role="alert">
        <CardTitle>Estimates</CardTitle>
        <p className="mb-3 text-sm">{messageFor(error)}</p>
        <Button variant="outline" onClick={() => void refetch()}>
          Try again
        </Button>
      </Card>
    );
  }
  const versions = [...(data?.items ?? [])].sort((a, b) => b.version - a.version);
  const draft = versions.find((v) => v.status === "DRAFT") ?? null;
  const sent = versions.find((v) => v.status !== "DRAFT" && v.status !== "SUPERSEDED") ?? null;
  const older = versions.filter((v) => v.id !== draft?.id && v.id !== sent?.id);
  const open = !FINAL.includes(request.status);

  return (
    <Card aria-labelledby="staff-estimates-title">
      <CardTitle id="staff-estimates-title">Estimates</CardTitle>
      {data && versions.length === 0 && !editor ? <p className="mb-3 text-sm">No estimate yet.</p> : null}

      {actionError ? (
        <p role="alert" className="mb-3 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          {actionError}
        </p>
      ) : null}

      {editor ? (
        <EstimateEditor
          orgId={orgId}
          requestId={request.id}
          draft={editor.draft}
          source={editor.source}
          onDone={() => {
            setEditor(null);
            refresh();
          }}
          onCancel={() => setEditor(null)}
        />
      ) : null}

      {[draft, sent].map((v) =>
        v && !(editor?.draft && editor.draft.id === v.id) ? (
          <section key={v.id} className="mb-4 rounded-md border p-3" aria-label={`Version ${v.version}`}>
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold">Version {v.version}</h3>
              <Badge>{STAFF_ESTIMATE_STATUS[v.status]}</Badge>
              <span className="text-xs text-muted-foreground">
                {v.submitted_at ? `sent ${formatDateTime(v.submitted_at, timeZone)}` : `created ${formatDateTime(v.created_at, timeZone)}`}
                {v.decided_at ? ` · decided ${formatDateTime(v.decided_at, timeZone)}${v.decided_by_name ? ` by ${v.decided_by_name}` : ""}` : ""}
              </span>
            </div>
            <EstimateTable estimate={v} />
            {v.rejection_reason ? <p className="mt-2 text-sm">Customer&apos;s reason: {v.rejection_reason}</p> : null}
            {open ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {v.status === "DRAFT" ? (
                  <>
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => setEditor({ draft: v, source: v })}>
                      Edit draft
                    </Button>
                    <Button
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        void run("Estimate sent to the customer", () =>
                          apiFetch(`/estimates/${v.id}/submit`, { method: "POST", orgId }),
                        )
                      }
                    >
                      Send to the customer
                    </Button>
                  </>
                ) : null}
                {v.status !== "DRAFT" && !draft ? (
                  <Button size="sm" variant="outline" disabled={busy || Boolean(editor)} onClick={() => setEditor({ draft: null, source: v })}>
                    New version
                  </Button>
                ) : null}
                {["DRAFT", "AWAITING_APPROVAL", "REJECTED"].includes(v.status) ? (
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => setWithdrawOf(v)}>
                    Withdraw
                  </Button>
                ) : null}
              </div>
            ) : null}
          </section>
        ) : null,
      )}

      {open && !draft && !sent && !editor && data ? (
        <Button variant="outline" onClick={() => setEditor({ draft: null, source: null })}>
          <Plus aria-hidden="true" />
          Create estimate
        </Button>
      ) : null}

      {older.length > 0 ? (
        <details className="mt-2">
          <summary className="cursor-pointer text-sm font-medium">Earlier versions ({older.length})</summary>
          <ul className="mt-2 flex flex-col gap-2">
            {older.map((v) => (
              <li key={v.id} className="rounded-md border p-3 text-sm">
                Version {v.version}: {STAFF_ESTIMATE_STATUS[v.status]} · total {v.total_display}
                {v.rejection_reason ? ` · reason: ${v.rejection_reason}` : ""}
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {withdrawOf ? (
        <WithdrawDialog
          estimate={withdrawOf}
          busy={busy}
          onClose={() => setWithdrawOf(null)}
          onConfirm={(reason) =>
            void run("Estimate withdrawn", async () => {
              await apiFetch(`/estimates/${withdrawOf.id}/withdraw`, { method: "POST", orgId, body: { reason } });
              setWithdrawOf(null);
            })
          }
        />
      ) : null}
    </Card>
  );
}

function WithdrawDialog({
  estimate,
  busy,
  onClose,
  onConfirm,
}: {
  estimate: Estimate;
  busy: boolean;
  onClose: () => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  return (
    <AlertDialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <AlertDialogContent>
        <AlertDialogTitle>Withdraw version {estimate.version}?</AlertDialogTitle>
        <AlertDialogDescription>
          The customer can no longer approve it. It stays in the history; you can create a new version later.
        </AlertDialogDescription>
        <Field id="withdraw-reason" label="Reason" required error={error}>
          <Textarea
            id="withdraw-reason"
            rows={2}
            maxLength={REASON_MAX}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            aria-invalid={Boolean(error)}
            aria-describedby={fieldDescribedBy("withdraw-reason", error)}
          />
        </Field>
        <DialogFooter>
          <AlertDialogCancel disabled={busy}>Back</AlertDialogCancel>
          <Button
            variant="destructive"
            disabled={busy}
            onClick={() => {
              const parsed = reasonSchema.safeParse(reason);
              if (!parsed.success) {
                setError(parsed.error.issues[0].message);
                return;
              }
              onConfirm(parsed.data);
            }}
          >
            {busy ? "Sending…" : "Withdraw"}
          </Button>
        </DialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function EstimateEditor({
  orgId,
  requestId,
  draft,
  source,
  onDone,
  onCancel,
}: {
  orgId: string;
  requestId: string;
  draft: Estimate | null;
  source: Estimate | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const {
    register,
    control,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<EstimateFormValues>({ resolver: zodResolver(estimateFormSchema), defaultValues: toForm(source) });
  const lines = useFieldArray({ control, name: "lines" });
  const [formError, setFormError] = useState<string | null>(null);

  const onSubmit = async (values: EstimateFormValues) => {
    setFormError(null);
    try {
      const body = toEstimateIn(values);
      if (draft) await apiFetch<Estimate>(`/estimates/${draft.id}`, { method: "PUT", orgId, body });
      else await apiFetch<Estimate>(`/requests/${requestId}/estimates`, { method: "POST", orgId, body });
      toast.success(draft ? "Draft saved" : "Draft created");
      onDone();
    } catch (err) {
      setFormError(messageFor(err)); // typed values stay in the form
    }
  };

  const title = draft ? `Edit draft (version ${draft.version})` : source ? `New version based on version ${source.version}` : "New estimate";
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="mb-4 flex flex-col gap-4 rounded-md border p-3" aria-label={title}>
      <h3 className="text-sm font-semibold">{title}</h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="est-minutes" label="Labor, minutes" required error={errors.labor_minutes?.message}>
          <Input
            id="est-minutes"
            inputMode="numeric"
            aria-invalid={Boolean(errors.labor_minutes)}
            aria-describedby={fieldDescribedBy("est-minutes", errors.labor_minutes?.message)}
            {...register("labor_minutes")}
          />
        </Field>
        <Field id="est-rate" label="Rate, som per hour" required error={errors.labor_rate?.message}>
          <Input
            id="est-rate"
            inputMode="decimal"
            placeholder="1500"
            aria-invalid={Boolean(errors.labor_rate)}
            aria-describedby={fieldDescribedBy("est-rate", errors.labor_rate?.message)}
            {...register("labor_rate")}
          />
        </Field>
      </div>

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-sm font-medium">Materials</legend>
        {lines.fields.length === 0 ? <p className="text-sm text-muted-foreground">No material lines.</p> : null}
        {lines.fields.map((f, i) => {
          const e = errors.lines?.[i];
          return (
            <div key={f.id} className="grid items-start gap-2 sm:grid-cols-[1fr_7rem_9rem_auto]" role="group" aria-label={`Line ${i + 1}`}>
              <Field id={`line-${i}-desc`} label="Item" error={e?.description?.message}>
                <Input
                  id={`line-${i}-desc`}
                  aria-invalid={Boolean(e?.description)}
                  aria-describedby={fieldDescribedBy(`line-${i}-desc`, e?.description?.message)}
                  {...register(`lines.${i}.description`)}
                />
              </Field>
              <Field id={`line-${i}-qty`} label="Quantity" error={e?.quantity?.message}>
                <Input
                  id={`line-${i}-qty`}
                  inputMode="numeric"
                  aria-invalid={Boolean(e?.quantity)}
                  aria-describedby={fieldDescribedBy(`line-${i}-qty`, e?.quantity?.message)}
                  {...register(`lines.${i}.quantity`)}
                />
              </Field>
              <Field id={`line-${i}-price`} label="Price, som" error={e?.unit_price?.message}>
                <Input
                  id={`line-${i}-price`}
                  inputMode="decimal"
                  aria-invalid={Boolean(e?.unit_price)}
                  aria-describedby={fieldDescribedBy(`line-${i}-price`, e?.unit_price?.message)}
                  {...register(`lines.${i}.unit_price`)}
                />
              </Field>
              <Button type="button" variant="outline" size="sm" className="sm:mt-7" onClick={() => lines.remove(i)} aria-label={`Remove line ${i + 1}`}>
                <Trash2 aria-hidden="true" />
              </Button>
            </div>
          );
        })}
        <div>
          <Button type="button" variant="outline" size="sm" onClick={() => lines.append({ inventory_item_id: null, description: "", quantity: "1", unit_price: "" })}>
            <Plus aria-hidden="true" />
            Add line
          </Button>
        </div>
      </fieldset>

      <p className="text-xs text-muted-foreground">Totals are calculated by the server (in tyiyn, no rounding) after saving.</p>
      {formError ? (
        <p role="alert" className="text-sm text-destructive">
          {formError}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : draft ? "Save draft" : "Create draft"}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel} disabled={isSubmitting}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
