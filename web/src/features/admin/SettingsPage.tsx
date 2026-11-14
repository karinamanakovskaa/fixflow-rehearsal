"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Card, CardTitle, Skeleton } from "@/components/ui/card";
import { DateField } from "@/components/ui/date-field";
import { Field, fieldDescribedBy, Input, Select } from "@/components/ui/form-controls";
import { ErrorCard, PageTitle } from "@/features/dispatcher/common";
import { apiFetch } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { Holiday, OrgSettings, Page, WeeklyInterval, WorkingHours } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ConfirmDialog, FormError, serverErrorToFields, SLA_RECALC_WARNING } from "./common";
import { WeeklyIntervalsEditor } from "./WeeklyIntervalsEditor";

/** ORG-01/02: organization name and time zone, weekly working hours, holidays. */
export function SettingsPage() {
  const { orgId } = useSession();
  const settings = useQuery({
    queryKey: queryKeys.adminSettings(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<OrgSettings>("/admin/settings", { orgId, signal }),
    enabled: Boolean(orgId),
  });
  const hours = useQuery({
    queryKey: queryKeys.workingHours(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<WorkingHours>("/admin/working-hours", { orgId, signal }),
    enabled: Boolean(orgId),
  });

  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Organization settings</PageTitle>
      <Card>
        <CardTitle>General</CardTitle>
        {settings.isPending ? <Skeleton className="h-24" /> : null}
        {settings.isError ? <ErrorCard error={settings.error} onRetry={() => void settings.refetch()} /> : null}
        {settings.data && orgId ? <GeneralForm key={settings.data.timezone + settings.data.name} orgId={orgId} settings={settings.data} /> : null}
      </Card>
      <Card>
        <CardTitle>Working hours</CardTitle>
        <p className="mb-3 text-sm text-muted-foreground">
          Times are in the organization time zone{settings.data ? ` (${settings.data.timezone})` : ""}. SLA clocks run only
          inside these hours.
        </p>
        {hours.isPending ? <Skeleton className="h-60" /> : null}
        {hours.isError ? <ErrorCard error={hours.error} onRetry={() => void hours.refetch()} /> : null}
        {hours.data && orgId ? <HoursEditor key={JSON.stringify(hours.data)} orgId={orgId} intervals={hours.data.intervals} /> : null}
      </Card>
      {orgId ? <Holidays orgId={orgId} /> : null}
    </div>
  );
}

function timeZones(current: string): string[] {
  let zones: string[] = [];
  try {
    zones = Intl.supportedValuesOf("timeZone");
  } catch {
    zones = [];
  }
  return zones.includes(current) ? zones : [current, ...zones];
}

const generalSchema = z.object({
  name: z.string().trim().min(1, "Enter the organization name.").max(200, "At most 200 characters."),
  timezone: z.string().min(1, "Choose a time zone."),
});
type GeneralValues = z.infer<typeof generalSchema>;

function GeneralForm({ orgId, settings }: { orgId: string; settings: OrgSettings }) {
  const queryClient = useQueryClient();
  const zones = useMemo(() => timeZones(settings.timezone), [settings.timezone]);
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState<GeneralValues | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<GeneralValues>({
    resolver: zodResolver(generalSchema),
    defaultValues: { name: settings.name, timezone: settings.timezone },
  });

  const send = async (values: GeneralValues) => {
    setFormError(null);
    try {
      const saved = await apiFetch<OrgSettings>("/admin/settings", { method: "PATCH", orgId, body: values });
      queryClient.setQueryData(queryKeys.adminSettings(orgId), saved);
      // The header, every date on screen and the SLA data depend on name/time zone.
      void queryClient.invalidateQueries({ queryKey: queryKeys.me });
      void queryClient.invalidateQueries({ queryKey: queryKeys.org(orgId) });
      toast.success("Settings saved");
    } catch (err) {
      setFormError(serverErrorToFields(err, setError, ["name", "timezone"]));
    }
  };

  const onSubmit = async (values: GeneralValues) => {
    if (values.timezone !== settings.timezone) setPending(values);
    else await send(values);
  };

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-col gap-3">
      <Field id="org-name" label="Name" required error={errors.name?.message}>
        <Input id="org-name" aria-invalid={Boolean(errors.name)} aria-describedby={fieldDescribedBy("org-name", errors.name?.message)} {...register("name")} />
      </Field>
      <Field id="org-timezone" label="Time zone" required error={errors.timezone?.message} hint="All dates are shown in this zone.">
        <Select
          id="org-timezone"
          aria-invalid={Boolean(errors.timezone)}
          aria-describedby={fieldDescribedBy("org-timezone", errors.timezone?.message, true)}
          {...register("timezone")}
        >
          {zones.map((z) => (
            <option key={z} value={z}>
              {z}
            </option>
          ))}
        </Select>
      </Field>
      <FormError message={formError} />
      <Button type="submit" className="w-fit" disabled={isSubmitting}>
        {isSubmitting ? "Saving…" : "Save settings"}
      </Button>
      {pending ? (
        <ConfirmDialog
          title="Change the time zone?"
          description={
            <>
              <p>
                New time zone: <strong>{pending.timezone}</strong>. Working hours and holidays will be read in this zone.
              </p>
              <p>{SLA_RECALC_WARNING}</p>
            </>
          }
          confirmLabel="Change time zone"
          onConfirm={() => send(pending)}
          onClose={() => setPending(null)}
        />
      ) : null}
    </form>
  );
}

function HoursEditor({ orgId, intervals }: { orgId: string; intervals: WeeklyInterval[] }) {
  const queryClient = useQueryClient();
  return (
    <WeeklyIntervalsEditor
      idPrefix="org-hours"
      initial={intervals}
      saveLabel="Save working hours"
      confirmText={SLA_RECALC_WARNING}
      onSave={async (next) => {
        const saved = await apiFetch<WorkingHours>("/admin/working-hours", { method: "PUT", orgId, body: { intervals: next } });
        queryClient.setQueryData(queryKeys.workingHours(orgId), saved);
        void queryClient.invalidateQueries({ queryKey: queryKeys.requests(orgId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.overdueAll(orgId) });
        toast.success("Working hours saved. SLA deadlines were recalculated.");
      }}
    />
  );
}

const holidaySchema = z.object({
  day: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Choose a date."),
  name: z.string().trim().min(1, "Enter a name, e.g. “Independence Day”.").max(120, "At most 120 characters."),
});
type HolidayValues = z.infer<typeof holidaySchema>;

function Holidays({ orgId }: { orgId: string }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState<HolidayValues | null>(null);
  const [removing, setRemoving] = useState<Holiday | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const list = useQuery({
    queryKey: queryKeys.holidays(orgId),
    queryFn: ({ signal }) => apiFetch<Page<Holiday>>("/admin/holidays", { orgId, signal, query: { limit: 100 } }),
  });
  const {
    register,
    control,
    handleSubmit,
    setError,
    reset,
    formState: { errors },
  } = useForm<HolidayValues>({ resolver: zodResolver(holidaySchema), defaultValues: { day: "", name: "" } });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.holidays(orgId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.requests(orgId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.overdueAll(orgId) });
  };

  const add = async (values: HolidayValues) => {
    setFormError(null);
    try {
      await apiFetch<Holiday>("/admin/holidays", { method: "POST", orgId, body: values });
    } catch (err) {
      // Close the confirmation; the error is shown next to the field.
      setFormError(serverErrorToFields(err, setError, ["day", "name"]));
      return;
    }
    toast.success("Holiday added. SLA deadlines were recalculated.");
    reset();
    refresh();
  };

  return (
    <Card>
      <CardTitle>Holidays</CardTitle>
      <p className="mb-3 text-sm text-muted-foreground">A holiday is a non-working day for the SLA clock.</p>
      <form onSubmit={handleSubmit((v) => setAdding(v))} noValidate className="mb-4 flex flex-wrap items-start gap-3">
        <div className="w-44">
          <Field id="holiday-day" label="Date" required error={errors.day?.message}>
            <Controller
              control={control}
              name="day"
              render={({ field }) => (
                <DateField
                  id="holiday-day"
                  value={field.value}
                  onChange={(v, text) => field.onChange(v || text)}
                  onBlur={field.onBlur}
                  invalid={Boolean(errors.day)}
                  describedBy={fieldDescribedBy("holiday-day", errors.day?.message)}
                />
              )}
            />
          </Field>
        </div>
        <div className="min-w-56 flex-1">
          <Field id="holiday-name" label="Name" required error={errors.name?.message}>
            <Input
              id="holiday-name"
              aria-invalid={Boolean(errors.name)}
              aria-describedby={fieldDescribedBy("holiday-name", errors.name?.message)}
              {...register("name")}
            />
          </Field>
        </div>
        <Button type="submit" className="mt-7">
          Add holiday
        </Button>
      </form>
      <FormError message={formError} />
      {list.isPending ? <Skeleton className="h-20" /> : null}
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.data && list.data.items.length === 0 ? <p className="text-sm">No holidays yet.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border" aria-label="Holidays">
          {list.data.items.map((h) => (
            <li key={h.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
              <span>
                <strong>{formatDay(h.day)}</strong> · {h.name}
              </span>
              <Button variant="ghost" size="sm" onClick={() => setRemoving(h)} aria-label={`Remove holiday ${h.name}`}>
                <Trash2 aria-hidden="true" />
                Remove
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {adding ? (
        <ConfirmDialog
          title="Add this holiday?"
          description={
            <>
              <p>
                {formatDay(adding.day)} · {adding.name}
              </p>
              <p>{SLA_RECALC_WARNING}</p>
            </>
          }
          confirmLabel="Add holiday"
          onConfirm={() => add(adding)}
          onClose={() => setAdding(null)}
        />
      ) : null}
      {removing ? (
        <ConfirmDialog
          title="Remove this holiday?"
          destructive
          description={
            <>
              <p>
                {formatDay(removing.day)} · {removing.name} becomes a working day.
              </p>
              <p>{SLA_RECALC_WARNING}</p>
            </>
          }
          confirmLabel="Remove holiday"
          onConfirm={async () => {
            await apiFetch<void>(`/admin/holidays/${removing.id}`, { method: "DELETE", orgId });
            toast.success("Holiday removed. SLA deadlines were recalculated.");
            refresh();
          }}
          onClose={() => setRemoving(null)}
        />
      ) : null}
    </Card>
  );
}
