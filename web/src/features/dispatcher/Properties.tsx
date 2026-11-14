"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle, Skeleton } from "@/components/ui/card";
import { Field, fieldDescribedBy, Input, Label, Select, Textarea } from "@/components/ui/form-controls";
import { useUrlState } from "@/hooks/useUrlState";
import { ApiError, apiFetch } from "@/lib/api";
import { applyFieldErrors, messageFor } from "@/lib/errors";
import { queryKeys } from "@/lib/query-keys";
import {
  assetFormSchema,
  type AssetFormValues,
  propertyFormSchema,
  type PropertyFormValues,
} from "@/lib/schemas";
import type { AssetOut, Member, Page, PropertyOut } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ASSET_STATUS_LABELS, ErrorCard, PageTitle, Pager } from "./common";

const LIMIT = 20;

/** ASSET-01: serviced sites of the org with search; create a new one. */
export function PropertiesPage() {
  const { orgId } = useSession();
  const url = useUrlState();
  const q = url.get("q");
  const showInactive = url.get("inactive") === "1";
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const [search, setSearch] = useState(q);
  const [creating, setCreating] = useState(false);
  const params = { q: q || undefined, is_active: showInactive ? undefined : true, limit: LIMIT, offset };
  const { data, isPending, isError, error, refetch } = useQuery({
    queryKey: queryKeys.propertyList(orgId ?? "", params),
    queryFn: ({ signal }) => apiFetch<Page<PropertyOut>>("/properties", { orgId, signal, query: params }),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="flex flex-col gap-4">
      <PageTitle
        actions={
          !creating ? (
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden="true" />
              New property
            </Button>
          ) : null
        }
      >
        Properties
      </PageTitle>
      {creating && orgId ? (
        <Card>
          <CardTitle>New property</CardTitle>
          <PropertyForm orgId={orgId} property={null} onDone={() => setCreating(false)} />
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
          <Label htmlFor="prop-search">Search by name or address</Label>
          <Input id="prop-search" maxLength={100} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Button type="submit" variant="secondary">
          Search
        </Button>
        <label className="flex h-10 items-center gap-2 text-sm">
          <input type="checkbox" checked={showInactive} onChange={(e) => url.set({ inactive: e.target.checked ? "1" : null })} />
          Show deactivated
        </label>
      </form>
      {isError ? <ErrorCard error={error} onRetry={() => void refetch()} /> : null}
      {isPending ? <Skeleton className="h-40" /> : null}
      {data && data.items.length === 0 ? (
        <Card>
          <p className="text-sm">No properties found.</p>
        </Card>
      ) : null}
      {data && data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label="Properties">
          {data.items.map((p) => (
            <li key={p.id}>
              <Link href={`/properties/${p.id}`} className="flex flex-col gap-1 rounded-lg border bg-card p-4 hover:bg-accent">
                <span className="flex items-center gap-2 font-medium">
                  {p.name}
                  {!p.is_active ? <Badge>Deactivated</Badge> : null}
                </span>
                <span className="text-sm text-muted-foreground">{p.address}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
      {data ? <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} /> : null}
    </div>
  );
}

function PropertyForm({ orgId, property, onDone }: { orgId: string; property: PropertyOut | null; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<PropertyFormValues>({
    resolver: zodResolver(propertyFormSchema),
    defaultValues: {
      name: property?.name ?? "",
      address: property?.address ?? "",
      access_instructions: property?.access_instructions ?? "",
    },
  });
  const onSubmit = async (values: PropertyFormValues) => {
    setFormError(null);
    try {
      const saved = await apiFetch<PropertyOut>(property ? `/properties/${property.id}` : "/properties", {
        method: property ? "PATCH" : "POST",
        orgId,
        body: values,
      });
      toast.success(property ? "Property saved" : `Property “${saved.name}” created`);
      queryClient.setQueryData(queryKeys.property(orgId, saved.id), saved);
      void queryClient.invalidateQueries({ queryKey: queryKeys.properties(orgId) });
      onDone();
    } catch (err) {
      if (!applyFieldErrors(err, setError, ["name", "address", "access_instructions"])) setFormError(messageFor(err));
    }
  };
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-col gap-3">
      <Field id="prop-name" label="Name" required error={errors.name?.message}>
        <Input id="prop-name" aria-invalid={Boolean(errors.name)} aria-describedby={fieldDescribedBy("prop-name", errors.name?.message)} {...register("name")} />
      </Field>
      <Field id="prop-address" label="Address" required error={errors.address?.message}>
        <Input
          id="prop-address"
          aria-invalid={Boolean(errors.address)}
          aria-describedby={fieldDescribedBy("prop-address", errors.address?.message)}
          {...register("address")}
        />
      </Field>
      <Field id="prop-access" label="Access instructions (optional)" error={errors.access_instructions?.message}>
        <Textarea
          id="prop-access"
          rows={2}
          aria-invalid={Boolean(errors.access_instructions)}
          aria-describedby={fieldDescribedBy("prop-access", errors.access_instructions?.message)}
          {...register("access_instructions")}
        />
      </Field>
      {formError ? (
        <p role="alert" className="text-sm text-destructive">
          {formError}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : property ? "Save" : "Create property"}
        </Button>
        <Button type="button" variant="outline" disabled={isSubmitting} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** ASSET-01/02: one property, its equipment, and new equipment. */
export function PropertyPage() {
  const { id } = useParams<{ id: string }>();
  const { orgId, membership } = useSession();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [addingAsset, setAddingAsset] = useState(false);
  const [toggling, setToggling] = useState(false);
  const property = useQuery({
    queryKey: queryKeys.property(orgId ?? "", id),
    queryFn: ({ signal }) => apiFetch<PropertyOut>(`/properties/${id}`, { orgId, signal }),
    enabled: Boolean(orgId && id),
  });
  const assets = useQuery({
    queryKey: queryKeys.assets(orgId ?? "", id),
    queryFn: ({ signal }) => apiFetch<Page<AssetOut>>("/assets", { orgId, signal, query: { property_id: id, limit: 100 } }),
    enabled: Boolean(orgId && id),
  });

  if (property.isPending) return <Skeleton className="h-40" />;
  if (property.isError || !orgId) {
    return <ErrorCard title="Cannot open the property" error={property.error} onRetry={() => void property.refetch()} />;
  }
  const p = property.data;
  const toggleActive = async () => {
    setToggling(true);
    try {
      const saved = await apiFetch<PropertyOut>(`/properties/${p.id}`, { method: "PATCH", orgId, body: { is_active: !p.is_active } });
      queryClient.setQueryData(queryKeys.property(orgId, p.id), saved);
      void queryClient.invalidateQueries({ queryKey: queryKeys.properties(orgId) });
      toast.success(saved.is_active ? "Property activated" : "Property deactivated");
    } catch (err) {
      toast.error(messageFor(err));
    } finally {
      setToggling(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <Link href="/properties" className="inline-flex w-fit items-center gap-1 text-sm text-primary underline-offset-4 hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" />
        All properties
      </Link>
      <PageTitle>
        {p.name} {!p.is_active ? <Badge>Deactivated</Badge> : null}
      </PageTitle>
      <Card>
        {editing ? (
          <PropertyForm orgId={orgId} property={p} onDone={() => setEditing(false)} />
        ) : (
          <>
            <dl className="mb-4 grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[max-content_1fr]">
              <dt className="text-muted-foreground">Address</dt>
              <dd>{p.address}</dd>
              <dt className="text-muted-foreground">Access</dt>
              <dd className="whitespace-pre-wrap">{p.access_instructions || "—"}</dd>
              <dt className="text-muted-foreground">Customer</dt>
              <dd>
                {membership?.role === "ADMIN" ? (
                  <CustomerLink orgId={orgId} property={p} />
                ) : p.customer_membership_id ? (
                  "Linked to a customer"
                ) : (
                  "No customer linked (set by an admin)"
                )}
              </dd>
            </dl>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => setEditing(true)}>
                Edit
              </Button>
              <Button variant="outline" disabled={toggling} onClick={() => void toggleActive()}>
                {p.is_active ? "Deactivate" : "Activate"}
              </Button>
              <Button variant="outline" asChild>
                <Link href={`/requests?property_id=${p.id}`}>Requests of this property</Link>
              </Button>
            </div>
          </>
        )}
      </Card>

      <Card aria-labelledby="assets-title">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <CardTitle id="assets-title" className="mb-0">
            Equipment
          </CardTitle>
          {!addingAsset ? (
            <Button size="sm" onClick={() => setAddingAsset(true)}>
              <Plus aria-hidden="true" />
              Add equipment
            </Button>
          ) : null}
        </div>
        {addingAsset ? <AssetForm orgId={orgId} propertyId={p.id} onDone={() => setAddingAsset(false)} /> : null}
        {assets.isError ? <p className="text-sm text-destructive">{messageFor(assets.error)}</p> : null}
        {assets.data && assets.data.items.length === 0 ? <p className="text-sm">No equipment yet.</p> : null}
        {assets.data && assets.data.items.length > 0 ? (
          <ul className="flex flex-col gap-2" aria-label="Equipment of the property">
            {assets.data.items.map((a) => (
              <li key={a.id}>
                <Link href={`/assets/${a.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3 hover:bg-accent">
                  <span className="flex flex-col">
                    <span className="font-medium">
                      {a.name} ({a.code})
                    </span>
                    <span className="text-sm text-muted-foreground">
                      {a.asset_type}
                      {a.serial_number ? ` · S/N ${a.serial_number}` : ""}
                    </span>
                  </span>
                  <Badge>{ASSET_STATUS_LABELS[a.status]}</Badge>
                </Link>
              </li>
            ))}
          </ul>
        ) : null}
      </Card>
    </div>
  );
}

function AssetForm({ orgId, propertyId, onDone }: { orgId: string; propertyId: string; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<AssetFormValues>({
    resolver: zodResolver(assetFormSchema),
    defaultValues: { code: "", name: "", asset_type: "", serial_number: "", installed_on: "", status: "ACTIVE", notes: "" },
  });
  const onSubmit = async (values: AssetFormValues) => {
    setFormError(null);
    try {
      await apiFetch<AssetOut>("/assets", {
        method: "POST",
        orgId,
        body: {
          ...values,
          property_id: propertyId,
          serial_number: values.serial_number || null,
          installed_on: values.installed_on || null,
        },
      });
      toast.success("Equipment added");
      void queryClient.invalidateQueries({ queryKey: queryKeys.assetsAll(orgId) });
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.code === "ASSET_CODE_TAKEN") {
        setError("code", { type: "server", message: messageFor(err) });
        return;
      }
      if (!applyFieldErrors(err, setError, ["code", "name", "asset_type", "serial_number", "installed_on", "notes"])) {
        setFormError(messageFor(err));
      }
    }
  };
  const field = (name: keyof AssetFormValues, label: string, required = false, type = "text") => (
    <Field id={`asset-${name}`} label={label} required={required} error={errors[name]?.message}>
      <Input
        id={`asset-${name}`}
        type={type}
        aria-invalid={Boolean(errors[name])}
        aria-describedby={fieldDescribedBy(`asset-${name}`, errors[name]?.message)}
        {...register(name)}
      />
    </Field>
  );
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="mb-4 flex flex-col gap-3 rounded-md border p-3" aria-label="New equipment">
      <div className="grid gap-3 sm:grid-cols-2">
        {field("code", "Code (unique in the organization)", true)}
        {field("name", "Name", true)}
        {field("asset_type", "Type", true)}
        {field("serial_number", "Serial number (optional)")}
        {field("installed_on", "Installed on (optional)", false, "date")}
        <Field id="asset-status" label="Status">
          <Select id="asset-status" {...register("status")}>
            <option value="ACTIVE">Active</option>
            <option value="OUT_OF_SERVICE">Out of service</option>
          </Select>
        </Field>
      </div>
      <Field id="asset-notes" label="Notes (optional)" error={errors.notes?.message}>
        <Textarea id="asset-notes" rows={2} {...register("notes")} />
      </Field>
      {formError ? (
        <p role="alert" className="text-sm text-destructive">
          {formError}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : "Add equipment"}
        </Button>
        <Button type="button" variant="outline" onClick={onDone} disabled={isSubmitting}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * Admin only: link the property to a customer of this org (ASSET-01). The choice is the
 * active members with role CUSTOMER; the server checks the role again.
 */
function CustomerLink({ orgId, property }: { orgId: string; property: PropertyOut }) {
  const queryClient = useQueryClient();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const customers = useQuery({
    queryKey: queryKeys.memberList(orgId, { role: "CUSTOMER", is_active: true, limit: 100 }),
    queryFn: ({ signal }) =>
      apiFetch<Page<Member>>("/admin/members", { orgId, signal, query: { role: "CUSTOMER", is_active: true, limit: 100 } }),
  });
  const current = property.customer_membership_id ?? "";
  const known = customers.data?.items.some((m) => m.membership_id === current) ?? false;
  const change = async (value: string) => {
    setSaving(true);
    setError(null);
    try {
      const saved = await apiFetch<PropertyOut>(`/properties/${property.id}`, {
        method: "PATCH",
        orgId,
        body: { customer_membership_id: value || null },
      });
      queryClient.setQueryData(queryKeys.property(orgId, saved.id), saved);
      void queryClient.invalidateQueries({ queryKey: queryKeys.properties(orgId) });
      toast.success(value ? "Customer linked" : "Customer unlinked");
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor="prop-customer" className="sr-only">
        Customer
      </label>
      <Select
        id="prop-customer"
        className="max-w-sm"
        value={current}
        disabled={saving || customers.isPending}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? "prop-customer-error" : undefined}
        onChange={(e) => void change(e.target.value)}
      >
        <option value="">No customer</option>
        {current && customers.data && !known ? <option value={current}>Disabled or former customer</option> : null}
        {customers.data?.items.map((m) => (
          <option key={m.membership_id} value={m.membership_id}>
            {m.full_name} ({m.email})
          </option>
        ))}
      </Select>
      {customers.isError ? <span className="text-sm text-destructive">{messageFor(customers.error)}</span> : null}
      {error ? (
        <p id="prop-customer-error" role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
