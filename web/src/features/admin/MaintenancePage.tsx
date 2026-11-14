"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle, Skeleton } from "@/components/ui/card";
import { DateField } from "@/components/ui/date-field";
import { Field, fieldDescribedBy, Input, Select, Textarea } from "@/components/ui/form-controls";
import { ErrorCard, invalidateRequestViews, PageTitle, Pager, todayInZone } from "@/features/dispatcher/common";
import { useUrlState } from "@/hooks/useUrlState";
import { apiFetch } from "@/lib/api";
import { formatDay, plural, PRIORITY_LABELS } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { DESCRIPTION_MAX, DESCRIPTION_MIN, TITLE_MAX, TITLE_MIN } from "@/lib/schemas";
import type { AdminCategory, AssetOut, GenerateResult, MaintenancePlan, Page, PlanRequestItem } from "@/lib/types";
import { newCommandId } from "@/lib/utils";
import { useSession } from "@/providers/session";

import { ConfirmDialog, FormError, serverErrorToFields } from "./common";

const LIMIT = 20;
const FREQUENCY_LABELS = { WEEKLY: "Every week", MONTHLY: "Every month" } as const;

/** PM-01..05: plans with the next occurrence, create, disable, history, "Generate now". */
export function MaintenancePage() {
  const { orgId, membership } = useSession();
  const queryClient = useQueryClient();
  const url = useUrlState();
  const showDisabled = url.get("disabled") === "1";
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const [creating, setCreating] = useState(false);
  const [historyOf, setHistoryOf] = useState<string | null>(null);
  const [disabling, setDisabling] = useState<MaintenancePlan | null>(null);
  const [generating, setGenerating] = useState(false);
  const [lastRun, setLastRun] = useState<GenerateResult | null>(null);
  const params = { is_active: showDisabled ? undefined : true, limit: LIMIT, offset };
  const list = useQuery({
    queryKey: queryKeys.planList(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<Page<MaintenancePlan>>("/maintenance-plans", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });
  if (!orgId || !membership) return null;
  const today = todayInZone(membership.timezone);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.plans(orgId) });
    invalidateRequestViews(queryClient, orgId);
  };

  return (
    <div className="flex flex-col gap-4">
      <PageTitle
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setGenerating(true)}>
              <RefreshCw aria-hidden="true" />
              Generate now
            </Button>
            {!creating ? (
              <Button onClick={() => setCreating(true)}>
                <Plus aria-hidden="true" />
                New plan
              </Button>
            ) : null}
          </div>
        }
      >
        Maintenance plans
      </PageTitle>
      {lastRun ? (
        <Card role="status" aria-label="Generation result">
          <p className="text-sm">
            Generated up to {lastRun.as_of ? formatDay(lastRun.as_of) : "today"}: <strong>{lastRun.created}</strong>{" "}
            {lastRun.created === 1 ? "new request" : "new requests"}, {lastRun.already_existing} already existed (never duplicated),{" "}
            {plural(lastRun.skipped.length, "plan")} skipped.
          </p>
        </Card>
      ) : null}
      {creating ? (
        <Card>
          <CardTitle>New maintenance plan</CardTitle>
          <PlanForm orgId={orgId} today={today} onDone={() => setCreating(false)} onSaved={refresh} />
        </Card>
      ) : null}
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={showDisabled} onChange={(e) => url.set({ disabled: e.target.checked ? "1" : null })} />
        Show disabled plans
      </label>
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isPending ? <Skeleton className="h-40" /> : null}
      {list.data && list.data.items.length === 0 ? (
        <Card>
          <p className="text-sm">No maintenance plans yet.</p>
        </Card>
      ) : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label="Maintenance plans">
          {list.data.items.map((p) => (
            <li key={p.id} className="rounded-lg border bg-card p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex flex-col gap-1">
                  <span className="flex flex-wrap items-center gap-2 font-medium">
                    {p.title}
                    <Badge>{p.is_active ? "Active" : "Disabled"}</Badge>
                    {p.asset_status !== "ACTIVE" ? <Badge>Equipment {p.asset_status === "RETIRED" ? "retired" : "out of service"}</Badge> : null}
                  </span>
                  <span className="text-sm">
                    <Link href={`/assets/${p.asset_id}`} className="text-primary underline-offset-4 hover:underline">
                      {p.asset_code} · {p.asset_name}
                    </Link>{" "}
                    · {p.category_name} · {FREQUENCY_LABELS[p.frequency]} from {formatDay(p.first_date)} · Priority {PRIORITY_LABELS[p.priority]}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    Next occurrence: {p.is_active && p.next_occurrence ? formatDay(p.next_occurrence) : "none"} · Generated: {p.generated_count}
                    {p.last_occurrence_date ? ` (last ${formatDay(p.last_occurrence_date)})` : ""}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" aria-expanded={historyOf === p.id} onClick={() => setHistoryOf(historyOf === p.id ? null : p.id)}>
                    {historyOf === p.id ? "Hide requests" : "Generated requests"}
                  </Button>
                  {p.is_active ? (
                    <Button size="sm" variant="outline" onClick={() => setDisabling(p)}>
                      Disable
                    </Button>
                  ) : null}
                </div>
              </div>
              {historyOf === p.id ? <PlanHistory orgId={orgId} plan={p} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {list.data ? <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} /> : null}
      {disabling ? (
        <ConfirmDialog
          title={`Disable “${disabling.title}”?`}
          destructive
          description={<p>No new requests will be generated from this plan. Requests generated earlier stay and continue normally.</p>}
          confirmLabel="Disable plan"
          onConfirm={async () => {
            await apiFetch<MaintenancePlan>(`/maintenance-plans/${disabling.id}`, { method: "PATCH", orgId, body: { is_active: false } });
            toast.success("Plan disabled");
            refresh();
          }}
          onClose={() => setDisabling(null)}
        />
      ) : null}
      {generating ? (
        <ConfirmDialog
          title="Generate maintenance requests now?"
          description={
            <p>
              Every active plan gets a request for each due date up to today ({formatDay(today)}). Dates that already have a request are
              skipped, so running it twice creates nothing new.
            </p>
          }
          confirmLabel="Generate"
          onConfirm={async () => {
            const result = await apiFetch<GenerateResult>("/maintenance-plans/generate", {
              method: "POST",
              orgId,
              body: {},
              idempotencyKey: newCommandId(),
            });
            setLastRun(result);
            toast.success(`${plural(result.created, "new request", "new requests")} generated`);
            refresh();
          }}
          onClose={() => setGenerating(false)}
        />
      ) : null}
    </div>
  );
}

const planSchema = z.object({
  asset_id: z.string().min(1, "Choose the equipment."),
  category_id: z.string().min(1, "Choose a category."),
  title: z.string().trim().min(TITLE_MIN, `At least ${TITLE_MIN} characters.`).max(TITLE_MAX, `At most ${TITLE_MAX} characters.`),
  description: z
    .string()
    .trim()
    .min(DESCRIPTION_MIN, `At least ${DESCRIPTION_MIN} characters.`)
    .max(DESCRIPTION_MAX, `At most ${DESCRIPTION_MAX} characters.`),
  priority: z.enum(["LOW", "NORMAL", "HIGH"]),
  first_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Choose the first date."),
  frequency: z.enum(["WEEKLY", "MONTHLY"]),
});
type PlanValues = z.infer<typeof planSchema>;

function PlanForm({ orgId, today, onDone, onSaved }: { orgId: string; today: string; onDone: () => void; onSaved: () => void }) {
  const [formError, setFormError] = useState<string | null>(null);
  const assets = useQuery({
    queryKey: [...queryKeys.assetsAll(orgId), "active-options"],
    queryFn: ({ signal }) => apiFetch<Page<AssetOut>>("/assets", { orgId, signal, query: { status: "ACTIVE", limit: 100 } }),
  });
  const categories = useQuery({
    queryKey: queryKeys.adminCategories(orgId),
    queryFn: ({ signal }) => apiFetch<Page<AdminCategory>>("/admin/categories", { orgId, signal, query: { limit: 100 } }),
  });
  const {
    register,
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<PlanValues>({
    resolver: zodResolver(planSchema),
    defaultValues: { asset_id: "", category_id: "", title: "", description: "", priority: "NORMAL", first_date: today, frequency: "MONTHLY" },
  });
  const onSubmit = async (v: PlanValues) => {
    setFormError(null);
    try {
      const saved = await apiFetch<MaintenancePlan>("/maintenance-plans", { method: "POST", orgId, body: v });
      toast.success(`Plan “${saved.title}” created`);
      onSaved();
      onDone();
    } catch (err) {
      setFormError(serverErrorToFields(err, setError, ["asset_id", "category_id", "title", "description", "priority", "first_date", "frequency"]));
    }
  };
  const describedBy = (id: string, msg?: string) => ({ "aria-invalid": Boolean(msg), "aria-describedby": fieldDescribedBy(id, msg) });
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-3 sm:grid-cols-2">
      <Field id="plan-asset" label="Equipment" required error={errors.asset_id?.message}>
        <Select id="plan-asset" {...describedBy("plan-asset", errors.asset_id?.message)} {...register("asset_id")}>
          <option value="">{assets.isPending ? "Loading…" : "Choose active equipment"}</option>
          {assets.data?.items.map((a) => (
            <option key={a.id} value={a.id}>
              {a.code} · {a.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="plan-category" label="Category" required error={errors.category_id?.message}>
        <Select id="plan-category" {...describedBy("plan-category", errors.category_id?.message)} {...register("category_id")}>
          <option value="">Choose a category</option>
          {categories.data?.items
            .filter((c) => c.is_active)
            .map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
        </Select>
      </Field>
      <div className="sm:col-span-2">
        <Field id="plan-title" label="Title of each request" required error={errors.title?.message}>
          <Input id="plan-title" {...describedBy("plan-title", errors.title?.message)} {...register("title")} />
        </Field>
      </div>
      <div className="sm:col-span-2">
        <Field id="plan-description" label="Description of the work" required error={errors.description?.message}>
          <Textarea id="plan-description" rows={3} {...describedBy("plan-description", errors.description?.message)} {...register("description")} />
        </Field>
      </div>
      <Field id="plan-priority" label="Priority" required error={errors.priority?.message}>
        <Select id="plan-priority" {...register("priority")}>
          <option value="LOW">Low</option>
          <option value="NORMAL">Normal</option>
          <option value="HIGH">High</option>
        </Select>
      </Field>
      <Field id="plan-frequency" label="Repeats" required error={errors.frequency?.message}>
        <Select id="plan-frequency" {...register("frequency")}>
          <option value="WEEKLY">{FREQUENCY_LABELS.WEEKLY}</option>
          <option value="MONTHLY">{FREQUENCY_LABELS.MONTHLY}</option>
        </Select>
      </Field>
      <Field id="plan-first-date" label="First date" required error={errors.first_date?.message}>
        <Controller
          control={control}
          name="first_date"
          render={({ field }) => (
            <DateField
              id="plan-first-date"
              value={field.value}
              onChange={(v, text) => field.onChange(v || text)}
              onBlur={field.onBlur}
              invalid={Boolean(errors.first_date)}
              describedBy={fieldDescribedBy("plan-first-date", errors.first_date?.message)}
            />
          )}
        />
      </Field>
      <div className="flex flex-col gap-2 sm:col-span-2">
        <FormError message={formError} />
        <div className="flex gap-2">
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? "Creating…" : "Create plan"}
          </Button>
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={onDone}>
            Cancel
          </Button>
        </div>
      </div>
    </form>
  );
}

function PlanHistory({ orgId, plan }: { orgId: string; plan: MaintenancePlan }) {
  const [offset, setOffset] = useState(0);
  const history = useQuery({
    queryKey: [...queryKeys.planRequests(orgId, plan.id), offset],
    queryFn: ({ signal }) => apiFetch<Page<PlanRequestItem>>(`/maintenance-plans/${plan.id}/requests`, { orgId, signal, query: { limit: 10, offset } }),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="mt-3 border-t pt-3">
      <h3 className="mb-2 text-sm font-semibold">Requests generated from this plan</h3>
      {history.isPending ? <Skeleton className="h-16" /> : null}
      {history.isError ? <ErrorCard error={history.error} onRetry={() => void history.refetch()} /> : null}
      {history.data && history.data.items.length === 0 ? <p className="text-sm">Nothing generated yet.</p> : null}
      {history.data && history.data.items.length > 0 ? (
        <ul className="mb-2 flex flex-col divide-y text-sm" aria-label={`Requests of ${plan.title}`}>
          {history.data.items.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
              <Link href={`/requests/${r.id}`} className="text-primary underline-offset-4 hover:underline">
                {formatDay(r.occurrence_date)} · {r.title}
              </Link>
              <StatusBadge status={r.status} />
            </li>
          ))}
        </ul>
      ) : null}
      {history.data ? <Pager total={history.data.total} limit={10} offset={offset} onChange={setOffset} /> : null}
    </div>
  );
}
