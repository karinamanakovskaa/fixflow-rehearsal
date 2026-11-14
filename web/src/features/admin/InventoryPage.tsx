"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Plus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle, Skeleton } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Field, fieldDescribedBy, Input, Label } from "@/components/ui/form-controls";
import { ErrorCard, PageTitle, Pager } from "@/features/dispatcher/common";
import { useUrlState } from "@/hooks/useUrlState";
import { ApiError, apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { parseSomToTyiyn, tyiynToInput } from "@/lib/money";
import { queryKeys } from "@/lib/query-keys";
import type { InventoryItem, Page, Restock } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ConfirmDialog, FormError, serverErrorToFields } from "./common";

const LIMIT = 20;
const MAX_QUANTITY = 1_000_000;

/** INV-01/02/06: stock items, low-stock filter, restocks with a reason and their history. */
export function InventoryPage() {
  const { orgId, membership } = useSession();
  const queryClient = useQueryClient();
  const url = useUrlState();
  const lowOnly = url.get("low") === "1";
  const showInactive = url.get("inactive") === "1";
  const q = url.get("q");
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const [search, setSearch] = useState(q);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<InventoryItem | null>(null);
  const [restocking, setRestocking] = useState<InventoryItem | null>(null);
  const [historyOf, setHistoryOf] = useState<string | null>(null);
  const [toggling, setToggling] = useState<InventoryItem | null>(null);
  const params = { low_stock: lowOnly || undefined, include_inactive: showInactive || undefined, q: q || undefined, limit: LIMIT, offset };
  const list = useQuery({
    queryKey: queryKeys.inventoryList(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<Page<InventoryItem>>("/inventory/items", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });
  if (!orgId || !membership) return null;
  const timeZone = membership.timezone;
  const refresh = () => void queryClient.invalidateQueries({ queryKey: queryKeys.inventory(orgId) });

  return (
    <div className="flex flex-col gap-4">
      <PageTitle
        actions={
          !creating ? (
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden="true" />
              New item
            </Button>
          ) : null
        }
      >
        Inventory
      </PageTitle>
      {creating || editing ? (
        <Card>
          <CardTitle>{editing ? `Edit ${editing.code}` : "New stock item"}</CardTitle>
          <ItemForm
            key={editing?.id ?? "new"}
            orgId={orgId}
            item={editing}
            onDone={() => {
              setCreating(false);
              setEditing(null);
            }}
          />
        </Card>
      ) : null}
      <form
        role="search"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          url.set({ q: search.trim() });
        }}
      >
        <div className="flex min-w-56 flex-1 flex-col gap-1">
          <Label htmlFor="item-search">Search by code or name</Label>
          <Input id="item-search" maxLength={100} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Button type="submit" variant="secondary">
          Search
        </Button>
        <label className="flex h-10 items-center gap-2 text-sm">
          <input type="checkbox" checked={lowOnly} onChange={(e) => url.set({ low: e.target.checked ? "1" : null })} />
          Low stock only
        </label>
        <label className="flex h-10 items-center gap-2 text-sm">
          <input type="checkbox" checked={showInactive} onChange={(e) => url.set({ inactive: e.target.checked ? "1" : null })} />
          Show deactivated
        </label>
      </form>
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isPending ? <Skeleton className="h-40" /> : null}
      {list.data && list.data.items.length === 0 ? (
        <Card>
          <p className="text-sm">{lowOnly ? "No item is at or below its reorder threshold." : "No stock items found."}</p>
        </Card>
      ) : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label="Stock items">
          {list.data.items.map((item) => (
            <li key={item.id} className="rounded-lg border bg-card p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex flex-col gap-1">
                  <span className="flex flex-wrap items-center gap-2 font-medium">
                    <span className="font-mono text-sm">{item.code}</span> {item.name}
                    {item.is_low_stock ? (
                      <Badge className="border-amber-600 text-amber-800 dark:text-amber-300">
                        <AlertTriangle aria-hidden="true" />
                        Low stock
                      </Badge>
                    ) : null}
                    {!item.is_active ? <Badge>Deactivated</Badge> : null}
                  </span>
                  <span className="text-sm">
                    On hand: <strong>{item.on_hand}</strong> {item.unit} · Reorder at: {item.reorder_threshold} {item.unit} · Price:{" "}
                    {item.unit_price_display} per {item.unit}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => setRestocking(item)} disabled={!item.is_active}>
                    Restock
                  </Button>
                  <Button size="sm" variant="outline" aria-expanded={historyOf === item.id} onClick={() => setHistoryOf(historyOf === item.id ? null : item.id)}>
                    {historyOf === item.id ? "Hide history" : "Restock history"}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setCreating(false);
                      setEditing(item);
                    }}
                  >
                    Edit
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => setToggling(item)}>
                    {item.is_active ? "Deactivate" : "Activate"}
                  </Button>
                </div>
              </div>
              {historyOf === item.id ? <RestockHistory orgId={orgId} item={item} timeZone={timeZone} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {list.data ? <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} /> : null}
      {restocking ? <RestockDialog orgId={orgId} item={restocking} onClose={() => setRestocking(null)} onDone={refresh} /> : null}
      {toggling ? (
        <ConfirmDialog
          title={toggling.is_active ? `Deactivate ${toggling.code}?` : `Activate ${toggling.code}?`}
          destructive={toggling.is_active}
          description={
            <p>
              {toggling.is_active
                ? "Technicians can no longer write it off. Past usage and restocks stay."
                : "Technicians can write it off again."}
            </p>
          }
          confirmLabel={toggling.is_active ? "Deactivate" : "Activate"}
          onConfirm={async () => {
            await apiFetch<InventoryItem>(`/inventory/items/${toggling.id}`, { method: "PATCH", orgId, body: { is_active: !toggling.is_active } });
            toast.success("Saved");
            refresh();
          }}
          onClose={() => setToggling(null)}
        />
      ) : null}
    </div>
  );
}

const quantity = (label: string, min: number) =>
  z.coerce
    .number({ message: `Enter ${label}.` })
    .int("Whole units only.")
    .min(min, min === 0 ? "Cannot be negative." : "At least 1.")
    .max(MAX_QUANTITY, `At most ${MAX_QUANTITY.toLocaleString("en")}.`);

const itemSchema = z.object({
  code: z
    .string()
    .trim()
    .min(1, "Enter a code.")
    .max(64, "At most 64 characters.")
    .regex(/^[A-Za-z0-9][A-Za-z0-9_.-]*$/, "Letters, digits, “-”, “_” and “.” only; start with a letter or digit."),
  name: z.string().trim().min(1, "Enter a name.").max(200, "At most 200 characters."),
  unit: z.string().trim().min(1, "Enter a unit, e.g. pcs, m, l.").max(16, "At most 16 characters."),
  reorder_threshold: quantity("a threshold", 0),
  price: z.string().refine((v) => parseSomToTyiyn(v) !== null, "Enter a price in som, e.g. 450 or 450.50."),
  initial_quantity: quantity("a quantity", 0),
});
type ItemInput = z.input<typeof itemSchema>;
type ItemValues = z.output<typeof itemSchema>;

function ItemForm({ orgId, item, onDone }: { orgId: string; item: InventoryItem | null; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<ItemInput, unknown, ItemValues>({
    resolver: zodResolver(itemSchema),
    defaultValues: {
      code: item?.code ?? "",
      name: item?.name ?? "",
      unit: item?.unit ?? "pcs",
      reorder_threshold: item?.reorder_threshold ?? 0,
      price: item ? tyiynToInput(item.unit_price_tyiyn) : "",
      initial_quantity: 0,
    },
  });
  const onSubmit = async (v: ItemValues) => {
    setFormError(null);
    const unit_price_tyiyn = parseSomToTyiyn(v.price) ?? 0;
    const body = item
      ? { name: v.name, unit: v.unit, reorder_threshold: v.reorder_threshold, unit_price_tyiyn }
      : { code: v.code, name: v.name, unit: v.unit, reorder_threshold: v.reorder_threshold, unit_price_tyiyn, initial_quantity: v.initial_quantity };
    try {
      const saved = await apiFetch<InventoryItem>(item ? `/inventory/items/${item.id}` : "/inventory/items", {
        method: item ? "PATCH" : "POST",
        orgId,
        body,
      });
      toast.success(item ? `${saved.code} saved` : `${saved.code} created`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.inventory(orgId) });
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.status === 422 && err.fieldErrors.unit_price_tyiyn) {
        setError("price", { type: "server", message: err.fieldErrors.unit_price_tyiyn });
      }
      setFormError(serverErrorToFields(err, setError, ["code", "name", "unit", "reorder_threshold", "initial_quantity"]));
    }
  };
  const field = (name: keyof ItemInput, id: string) => ({
    id,
    "aria-invalid": Boolean(errors[name]),
    "aria-describedby": fieldDescribedBy(id, errors[name]?.message),
    ...register(name),
  });
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-3 sm:grid-cols-2">
      <Field id="item-code" label="Code" required error={errors.code?.message}>
        <Input {...field("code", "item-code")} disabled={Boolean(item)} />
      </Field>
      <Field id="item-name" label="Name" required error={errors.name?.message}>
        <Input {...field("name", "item-name")} />
      </Field>
      <Field id="item-unit" label="Unit" required error={errors.unit?.message}>
        <Input {...field("unit", "item-unit")} />
      </Field>
      <Field id="item-price" label="Price per unit, som" required error={errors.price?.message}>
        <Input {...field("price", "item-price")} inputMode="decimal" />
      </Field>
      <Field id="item-threshold" label="Reorder threshold" required error={errors.reorder_threshold?.message}>
        <Input {...field("reorder_threshold", "item-threshold")} type="number" min={0} step={1} inputMode="numeric" />
      </Field>
      {!item ? (
        <Field id="item-initial" label="Initial stock" error={errors.initial_quantity?.message}>
          <Input {...field("initial_quantity", "item-initial")} type="number" min={0} step={1} inputMode="numeric" />
        </Field>
      ) : null}
      <div className="flex flex-col gap-2 sm:col-span-2">
        {item ? <p className="text-sm text-muted-foreground">The stock level changes only through restocks and write-offs.</p> : null}
        <FormError message={formError} />
        <div className="flex gap-2">
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? "Saving…" : item ? "Save item" : "Create item"}
          </Button>
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={onDone}>
            Cancel
          </Button>
        </div>
      </div>
    </form>
  );
}

const restockSchema = z.object({
  quantity: quantity("a quantity", 1),
  reason: z.string().trim().min(3, "Give a reason (at least 3 characters).").max(200, "At most 200 characters."),
});
type RestockInput = z.input<typeof restockSchema>;
type RestockValues = z.output<typeof restockSchema>;

function RestockDialog({ orgId, item, onClose, onDone }: { orgId: string; item: InventoryItem; onClose: () => void; onDone: () => void }) {
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<RestockInput, unknown, RestockValues>({ resolver: zodResolver(restockSchema), defaultValues: { quantity: "", reason: "" } });
  const onSubmit = async (v: RestockValues) => {
    setFormError(null);
    try {
      const saved = await apiFetch<Restock>(`/inventory/items/${item.id}/restocks`, { method: "POST", orgId, body: v });
      toast.success(`${item.code}: +${saved.quantity} ${item.unit}${saved.on_hand_after !== null ? `, now ${saved.on_hand_after}` : ""}`);
      onDone();
      onClose();
    } catch (err) {
      setFormError(serverErrorToFields(err, setError, ["quantity", "reason"]));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && !isSubmitting && onClose()}>
      <DialogContent>
        <DialogTitle>
          Restock {item.code} · {item.name}
        </DialogTitle>
        <DialogDescription>
          Now on hand: {item.on_hand} {item.unit}.
        </DialogDescription>
        <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-col gap-3">
          <Field id="restock-quantity" label={`Quantity to add, ${item.unit}`} required error={errors.quantity?.message}>
            <Input
              id="restock-quantity"
              type="number"
              min={1}
              step={1}
              inputMode="numeric"
              aria-invalid={Boolean(errors.quantity)}
              aria-describedby={fieldDescribedBy("restock-quantity", errors.quantity?.message)}
              {...register("quantity")}
            />
          </Field>
          <Field id="restock-reason" label="Reason" required error={errors.reason?.message}>
            <Input
              id="restock-reason"
              placeholder="e.g. Delivery from supplier"
              aria-invalid={Boolean(errors.reason)}
              aria-describedby={fieldDescribedBy("restock-reason", errors.reason?.message)}
              {...register("reason")}
            />
          </Field>
          <FormError message={formError} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" disabled={isSubmitting} onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? "Saving…" : "Add stock"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RestockHistory({ orgId, item, timeZone }: { orgId: string; item: InventoryItem; timeZone: string }) {
  const [offset, setOffset] = useState(0);
  const history = useQuery({
    queryKey: [...queryKeys.restocks(orgId, item.id), offset],
    queryFn: ({ signal }) => apiFetch<Page<Restock>>(`/inventory/items/${item.id}/restocks`, { orgId, signal, query: { limit: 10, offset } }),
    placeholderData: keepPreviousData,
  });
  return (
    <div className="mt-3 border-t pt-3">
      <h3 className="mb-2 text-sm font-semibold">Restock history</h3>
      {history.isPending ? <Skeleton className="h-16" /> : null}
      {history.isError ? <ErrorCard error={history.error} onRetry={() => void history.refetch()} /> : null}
      {history.data && history.data.items.length === 0 ? <p className="text-sm">No restocks yet.</p> : null}
      {history.data && history.data.items.length > 0 ? (
        <ul className="mb-2 flex flex-col divide-y text-sm" aria-label={`Restock history of ${item.code}`}>
          {history.data.items.map((r) => (
            <li key={r.id} className="flex flex-wrap justify-between gap-2 py-1.5">
              <span>
                <strong>
                  +{r.quantity} {item.unit}
                </strong>{" "}
                · {r.reason}
              </span>
              <span className="text-muted-foreground">
                {r.created_by_name ?? "Unknown"} · {formatDateTime(r.created_at, timeZone)}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {history.data ? <Pager total={history.data.total} limit={10} offset={offset} onChange={setOffset} /> : null}
    </div>
  );
}
