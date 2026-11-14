"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle, Skeleton } from "@/components/ui/card";
import { DateTimeField } from "@/components/ui/date-field";
import { Field, fieldDescribedBy, Input, Label, Select } from "@/components/ui/form-controls";
import { ErrorCard, PageTitle, Pager } from "@/features/dispatcher/common";
import { useUrlState } from "@/hooks/useUrlState";
import { ApiError, apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime, plural, zonedLocalToIso } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { LOCAL_DATE_TIME, LOCAL_DATE_TIME_MESSAGE } from "@/lib/schemas";
import type { AdminTechnician, Member, Page, Role, Skill, TimeOff } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ConfirmDialog, FormError, ROLE_LABELS, serverErrorToFields } from "./common";
import { WeeklyIntervalsEditor } from "./WeeklyIntervalsEditor";

const LIMIT = 20;
const ROLES: Role[] = ["ADMIN", "DISPATCHER", "TECHNICIAN", "CUSTOMER"];

/** ORG-01/04, ROLE-05, SCHED-01: members with roles and active flag, technician profiles. */
export function StaffPage() {
  const { orgId, membership } = useSession();
  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Staff and members</PageTitle>
      {orgId ? <Members orgId={orgId} ownMembershipId={membership?.membership_id ?? null} /> : null}
      {orgId && membership ? <Technicians orgId={orgId} timeZone={membership.timezone} /> : null}
    </div>
  );
}

function Members({ orgId, ownMembershipId }: { orgId: string; ownMembershipId: string | null }) {
  const queryClient = useQueryClient();
  const url = useUrlState();
  const role = url.get("role");
  const active = url.get("active"); // "", "1", "0"
  const q = url.get("q");
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const [search, setSearch] = useState(q);
  const [adding, setAdding] = useState(false);
  const [toggling, setToggling] = useState<Member | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [busyRow, setBusyRow] = useState<string | null>(null);
  const params = {
    role: role || undefined,
    is_active: active === "1" ? true : active === "0" ? false : undefined,
    q: q || undefined,
    limit: LIMIT,
    offset,
  };
  const list = useQuery({
    queryKey: queryKeys.memberList(orgId, params),
    queryFn: ({ signal }) => apiFetch<Page<Member>>("/admin/members", { orgId, signal, query: params }),
    placeholderData: keepPreviousData,
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.members(orgId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.technicians(orgId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.technicianOptions(orgId) });
  };

  const changeRole = async (m: Member, next: Role) => {
    setBusyRow(m.membership_id);
    setRowErrors((errors) => {
      const rest = { ...errors };
      delete rest[m.membership_id];
      return rest;
    });
    try {
      await apiFetch<Member>(`/admin/members/${m.membership_id}`, { method: "PATCH", orgId, body: { role: next } });
      toast.success(`${m.full_name} is now ${ROLE_LABELS[next].toLowerCase()}`);
      refresh();
    } catch (err) {
      setRowErrors((e) => ({ ...e, [m.membership_id]: messageFor(err) }));
    } finally {
      setBusyRow(null);
    }
  };

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <CardTitle className="mb-0">Members</CardTitle>
        {!adding ? (
          <Button onClick={() => setAdding(true)}>
            <Plus aria-hidden="true" />
            Add member
          </Button>
        ) : null}
      </div>
      {adding ? (
        <div className="mb-4 rounded-md border p-4">
          <AddMemberForm
            orgId={orgId}
            onDone={(saved) => {
              setAdding(false);
              if (saved) refresh();
            }}
          />
        </div>
      ) : null}
      <form
        role="search"
        className="mb-3 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          url.set({ q: search.trim() });
        }}
      >
        <div className="flex min-w-48 flex-1 flex-col gap-1">
          <Label htmlFor="member-search">Search by name or email</Label>
          <Input id="member-search" maxLength={100} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Button type="submit" variant="secondary">
          Search
        </Button>
        <div className="flex flex-col gap-1">
          <Label htmlFor="member-role-filter">Role</Label>
          <Select id="member-role-filter" className="w-40" value={role} onChange={(e) => url.set({ role: e.target.value })}>
            <option value="">All roles</option>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABELS[r]}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="member-active-filter">Status</Label>
          <Select id="member-active-filter" className="w-36" value={active} onChange={(e) => url.set({ active: e.target.value })}>
            <option value="">All</option>
            <option value="1">Active</option>
            <option value="0">Disabled</option>
          </Select>
        </div>
      </form>
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.isPending ? <Skeleton className="h-40" /> : null}
      {list.data && list.data.items.length === 0 ? <p className="text-sm">No members found.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="mb-3 flex flex-col divide-y rounded-md border" aria-label="Members">
          {list.data.items.map((m) => {
            const roleId = `member-role-${m.membership_id}`;
            const rowError = rowErrors[m.membership_id];
            const isSelf = m.membership_id === ownMembershipId;
            return (
              <li key={m.membership_id} className="flex flex-col gap-2 p-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex flex-col">
                  <span className="flex flex-wrap items-center gap-2 font-medium">
                    {m.full_name}
                    {isSelf ? <Badge>You</Badge> : null}
                    <Badge className={m.is_active ? "" : "border-destructive text-destructive"}>{m.is_active ? "Active" : "Disabled"}</Badge>
                  </span>
                  <span className="text-sm text-muted-foreground">{m.email}</span>
                </div>
                <div className="flex flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <label htmlFor={roleId} className="text-sm">
                      Role
                    </label>
                    <Select
                      id={roleId}
                      className="w-40"
                      value={m.role}
                      disabled={busyRow === m.membership_id}
                      aria-invalid={Boolean(rowError)}
                      aria-describedby={rowError ? `${roleId}-error` : undefined}
                      onChange={(e) => void changeRole(m, e.target.value as Role)}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {ROLE_LABELS[r]}
                        </option>
                      ))}
                    </Select>
                    <Button variant={m.is_active ? "outline" : "secondary"} size="sm" onClick={() => setToggling(m)}>
                      {m.is_active ? "Disable" : "Enable"}
                    </Button>
                  </div>
                  {rowError ? (
                    <p id={`${roleId}-error`} role="alert" className="text-sm text-destructive">
                      {rowError}
                    </p>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
      {list.data ? <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={(o) => url.set({ offset: o ? String(o) : null })} /> : null}
      {toggling ? (
        <ConfirmDialog
          title={toggling.is_active ? `Disable ${toggling.full_name}?` : `Enable ${toggling.full_name}?`}
          destructive={toggling.is_active}
          description={
            toggling.is_active ? (
              <>
                <p>They can no longer act in this organization. If this is their last active organization, they are signed out everywhere.</p>
                <p>A disabled technician gets no new visits. Their requests, notes and history stay.</p>
              </>
            ) : (
              <p>They can sign in and work in this organization again with their role ({ROLE_LABELS[toggling.role].toLowerCase()}).</p>
            )
          }
          confirmLabel={toggling.is_active ? "Disable" : "Enable"}
          onConfirm={async () => {
            await apiFetch<Member>(`/admin/members/${toggling.membership_id}`, {
              method: "PATCH",
              orgId,
              body: { is_active: !toggling.is_active },
            });
            toast.success(toggling.is_active ? `${toggling.full_name} disabled` : `${toggling.full_name} enabled`);
            refresh();
          }}
          onClose={() => setToggling(null)}
        />
      ) : null}
    </Card>
  );
}

const memberSchema = z.object({
  email: z.string().trim().regex(/^[^@\s]+@[^@\s]+$/, "Enter a valid email address.").max(254),
  full_name: z.string().trim().min(1, "Enter the full name.").max(200, "At most 200 characters."),
  role: z.enum(["ADMIN", "DISPATCHER", "TECHNICIAN", "CUSTOMER"]),
  password: z
    .string()
    .refine((v) => v === "" || v.length >= 8, "At least 8 characters.")
    .refine((v) => v.length <= 256, "At most 256 characters."),
});
type MemberValues = z.infer<typeof memberSchema>;

function AddMemberForm({ orgId, onDone }: { orgId: string; onDone: (saved: boolean) => void }) {
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<MemberValues>({
    resolver: zodResolver(memberSchema),
    defaultValues: { email: "", full_name: "", role: "TECHNICIAN", password: "" },
  });
  const onSubmit = async (values: MemberValues) => {
    setFormError(null);
    try {
      const body = { ...values, password: values.password || undefined };
      const saved = await apiFetch<Member>("/admin/members", { method: "POST", orgId, body });
      toast.success(`${saved.full_name} added as ${ROLE_LABELS[saved.role].toLowerCase()}`);
      onDone(true);
    } catch (err) {
      setFormError(serverErrorToFields(err, setError, ["email", "full_name", "role", "password"]));
    }
  };
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="grid gap-3 sm:grid-cols-2">
      <Field id="new-member-email" label="Email" required error={errors.email?.message}>
        <Input
          id="new-member-email"
          type="email"
          autoComplete="off"
          aria-invalid={Boolean(errors.email)}
          aria-describedby={fieldDescribedBy("new-member-email", errors.email?.message)}
          {...register("email")}
        />
      </Field>
      <Field id="new-member-name" label="Full name" required error={errors.full_name?.message}>
        <Input
          id="new-member-name"
          aria-invalid={Boolean(errors.full_name)}
          aria-describedby={fieldDescribedBy("new-member-name", errors.full_name?.message)}
          {...register("full_name")}
        />
      </Field>
      <Field id="new-member-role" label="Role" required error={errors.role?.message}>
        <Select id="new-member-role" aria-invalid={Boolean(errors.role)} {...register("role")}>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {ROLE_LABELS[r]}
            </option>
          ))}
        </Select>
      </Field>
      <Field
        id="new-member-password"
        label="Password for a new account"
        error={errors.password?.message}
        hint="Only for a person without a FixFlow account. An existing account keeps its own password."
      >
        <Input
          id="new-member-password"
          type="password"
          autoComplete="new-password"
          aria-invalid={Boolean(errors.password)}
          aria-describedby={fieldDescribedBy("new-member-password", errors.password?.message, true)}
          {...register("password")}
        />
      </Field>
      <div className="flex flex-col gap-2 sm:col-span-2">
        <FormError message={formError} />
        <div className="flex gap-2">
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? "Adding…" : "Add member"}
          </Button>
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={() => onDone(false)}>
            Cancel
          </Button>
        </div>
      </div>
    </form>
  );
}

function Technicians({ orgId, timeZone }: { orgId: string; timeZone: string }) {
  const list = useQuery({
    queryKey: queryKeys.technicians(orgId),
    queryFn: ({ signal }) => apiFetch<Page<AdminTechnician>>("/admin/technicians", { orgId, signal, query: { limit: 100 } }),
  });
  const skills = useQuery({
    queryKey: queryKeys.skills(orgId),
    queryFn: ({ signal }) => apiFetch<Page<Skill>>("/admin/skills", { orgId, signal, query: { limit: 100 } }),
  });
  const [openId, setOpenId] = useState<string | null>(null);

  return (
    <Card>
      <CardTitle>Technicians</CardTitle>
      <p className="mb-3 text-sm text-muted-foreground">
        Skills decide which categories a technician can take; weekly availability and time off decide when.
      </p>
      {list.isPending ? <Skeleton className="h-24" /> : null}
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.data && list.data.items.length === 0 ? <p className="text-sm">No technicians yet. Add a member with the technician role.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label="Technicians">
          {list.data.items.map((t) => (
            <li key={t.id} className="rounded-md border">
              <button
                type="button"
                className="flex w-full flex-wrap items-center justify-between gap-2 p-3 text-left hover:bg-accent"
                aria-expanded={openId === t.id}
                onClick={() => setOpenId(openId === t.id ? null : t.id)}
              >
                <span className="font-medium">{t.full_name}</span>
                <span className="flex flex-wrap gap-1 text-sm text-muted-foreground">
                  <Badge>{t.is_active ? "Takes jobs" : "No new jobs"}</Badge>
                  <Badge>
                    {plural(t.skill_ids.length, "skill")}
                  </Badge>
                </span>
              </button>
              {openId === t.id ? (
                <TechnicianPanel orgId={orgId} technician={t} skills={skills.data?.items ?? []} timeZone={timeZone} />
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

function TechnicianPanel({
  orgId,
  technician: t,
  skills,
  timeZone,
}: {
  orgId: string;
  technician: AdminTechnician;
  skills: Skill[];
  timeZone: string;
}) {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string[]>(t.skill_ids);
  const [savingSkills, setSavingSkills] = useState(false);
  const [skillError, setSkillError] = useState<string | null>(null);
  const [toggling, setToggling] = useState(false);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.technicians(orgId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.schedules(orgId) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.candidatesAll(orgId) });
  };
  const visibleSkills = skills.filter((s) => s.is_active || t.skill_ids.includes(s.id));

  const saveSkills = async () => {
    setSavingSkills(true);
    setSkillError(null);
    try {
      await apiFetch<AdminTechnician>(`/admin/technicians/${t.id}/skills`, { method: "PUT", orgId, body: { skill_ids: selected } });
      toast.success("Skills saved");
      refresh();
    } catch (err) {
      setSkillError(messageFor(err));
    } finally {
      setSavingSkills(false);
    }
  };

  return (
    <div className="flex flex-col gap-5 border-t p-3">
      <p className="text-sm text-muted-foreground">{t.email}</p>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm">{t.is_active ? "This technician can get new visits." : "This technician gets no new visits."}</span>
        <Button variant="outline" size="sm" onClick={() => setToggling(true)}>
          {t.is_active ? "Stop new jobs" : "Allow new jobs"}
        </Button>
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-semibold">Skills</legend>
        {visibleSkills.length === 0 ? <p className="text-sm">No skills yet. Create them under “Categories & skills”.</p> : null}
        <div className="flex flex-wrap gap-3">
          {visibleSkills.map((s) => (
            <label key={s.id} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={selected.includes(s.id)}
                onChange={(e) => setSelected((list) => (e.target.checked ? [...list, s.id] : list.filter((x) => x !== s.id)))}
              />
              {s.name}
              {!s.is_active ? " (inactive)" : ""}
            </label>
          ))}
        </div>
        <FormError message={skillError} />
        <Button size="sm" className="w-fit" disabled={savingSkills} onClick={() => void saveSkills()}>
          {savingSkills ? "Saving…" : "Save skills"}
        </Button>
      </fieldset>
      <section aria-label={`Weekly availability of ${t.full_name}`} className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">Weekly availability ({timeZone})</h3>
        <WeeklyIntervalsEditor
          idPrefix={`avail-${t.id}`}
          initial={t.availability}
          saveLabel="Save availability"
          onSave={async (intervals) => {
            await apiFetch<AdminTechnician>(`/admin/technicians/${t.id}/availability`, { method: "PUT", orgId, body: { intervals } });
            toast.success("Availability saved");
            refresh();
          }}
        />
      </section>
      <TimeOffBlock orgId={orgId} technician={t} timeZone={timeZone} onChanged={refresh} />
      {toggling ? (
        <ConfirmDialog
          title={t.is_active ? `Stop new jobs for ${t.full_name}?` : `Allow new jobs for ${t.full_name}?`}
          destructive={t.is_active}
          description={
            t.is_active ? (
              <p>Dispatchers can no longer assign new visits to this technician. Existing visits and history stay.</p>
            ) : (
              <p>Dispatchers can assign new visits to this technician again.</p>
            )
          }
          confirmLabel={t.is_active ? "Stop new jobs" : "Allow new jobs"}
          onConfirm={async () => {
            await apiFetch<AdminTechnician>(`/admin/technicians/${t.id}`, { method: "PATCH", orgId, body: { is_active: !t.is_active } });
            toast.success("Saved");
            refresh();
          }}
          onClose={() => setToggling(false)}
        />
      ) : null}
    </div>
  );
}

const timeOffSchema = z
  .object({
    start: z.string().min(1, "Choose the start.").regex(LOCAL_DATE_TIME, LOCAL_DATE_TIME_MESSAGE),
    end: z.string().min(1, "Choose the end.").regex(LOCAL_DATE_TIME, LOCAL_DATE_TIME_MESSAGE),
    reason: z.string().max(200, "At most 200 characters."),
  })
  .refine((v) => !v.start || !v.end || v.end > v.start, { path: ["end"], message: "The end must be after the start." });
type TimeOffValues = z.infer<typeof timeOffSchema>;

function TimeOffBlock({
  orgId,
  technician: t,
  timeZone,
  onChanged,
}: {
  orgId: string;
  technician: AdminTechnician;
  timeZone: string;
  onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const [removing, setRemoving] = useState<TimeOff | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const list = useQuery({
    queryKey: queryKeys.timeOff(orgId, t.id),
    queryFn: ({ signal }) => apiFetch<Page<TimeOff>>(`/admin/technicians/${t.id}/time-off`, { orgId, signal, query: { limit: 100 } }),
  });
  const {
    register,
    control,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<TimeOffValues>({ resolver: zodResolver(timeOffSchema), defaultValues: { start: "", end: "", reason: "" } });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.timeOff(orgId, t.id) });
    onChanged();
  };
  const onSubmit = async (v: TimeOffValues) => {
    setFormError(null);
    try {
      await apiFetch<TimeOff>(`/admin/technicians/${t.id}/time-off`, {
        method: "POST",
        orgId,
        body: { start_at: zonedLocalToIso(v.start, timeZone), end_at: zonedLocalToIso(v.end, timeZone), reason: v.reason },
      });
      toast.success("Time off added");
      reset();
      refresh();
    } catch (err) {
      // The server reports start/end problems as `start_at` / `end_at`.
      if (err instanceof ApiError && err.status === 422) {
        const fe = err.fieldErrors;
        if (fe.start_at) setError("start", { type: "server", message: fe.start_at });
        if (fe.end_at) setError("end", { type: "server", message: fe.end_at });
        if (fe.reason) setError("reason", { type: "server", message: fe.reason });
        if (fe.start_at || fe.end_at || fe.reason) return;
      }
      setFormError(messageFor(err));
    }
  };
  const p = `timeoff-${t.id}`;
  return (
    <section aria-label={`Time off of ${t.full_name}`} className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">Time off and vacations</h3>
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.data && list.data.items.length === 0 ? <p className="text-sm">No time off planned.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border" aria-label="Time off">
          {list.data.items.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <span>
                {formatDateTime(o.start_at, timeZone)} – {formatDateTime(o.end_at, timeZone)}
                {o.reason ? ` · ${o.reason}` : ""}
              </span>
              <Button variant="ghost" size="sm" onClick={() => setRemoving(o)} aria-label={`Remove time off from ${formatDateTime(o.start_at, timeZone)}`}>
                <Trash2 aria-hidden="true" />
                Remove
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-wrap items-start gap-3">
        <div className="w-64">
          <Field id={`${p}-start`} label="From" required error={errors.start?.message}>
            <Controller
              control={control}
              name="start"
              render={({ field }) => (
                <DateTimeField
                  id={`${p}-start`}
                  timeLabel="From time (24 h)"
                  value={field.value}
                  onChange={field.onChange}
                  onBlur={field.onBlur}
                  invalid={Boolean(errors.start)}
                  describedBy={fieldDescribedBy(`${p}-start`, errors.start?.message)}
                />
              )}
            />
          </Field>
        </div>
        <div className="w-64">
          <Field id={`${p}-end`} label="Until" required error={errors.end?.message}>
            <Controller
              control={control}
              name="end"
              render={({ field }) => (
                <DateTimeField
                  id={`${p}-end`}
                  timeLabel="Until time (24 h)"
                  value={field.value}
                  onChange={field.onChange}
                  onBlur={field.onBlur}
                  invalid={Boolean(errors.end)}
                  describedBy={fieldDescribedBy(`${p}-end`, errors.end?.message)}
                />
              )}
            />
          </Field>
        </div>
        <div className="min-w-48 flex-1">
          <Field id={`${p}-reason`} label="Reason (optional)" error={errors.reason?.message}>
            <Input
              id={`${p}-reason`}
              aria-invalid={Boolean(errors.reason)}
              aria-describedby={fieldDescribedBy(`${p}-reason`, errors.reason?.message)}
              {...register("reason")}
            />
          </Field>
        </div>
        <Button type="submit" className="mt-7" disabled={isSubmitting}>
          {isSubmitting ? "Adding…" : "Add time off"}
        </Button>
      </form>
      <FormError message={formError} />
      {removing ? (
        <ConfirmDialog
          title="Remove this time off?"
          destructive
          description={<p>The technician becomes available in this period again.</p>}
          confirmLabel="Remove"
          onConfirm={async () => {
            await apiFetch<void>(`/admin/technicians/${t.id}/time-off/${removing.id}`, { method: "DELETE", orgId });
            toast.success("Time off removed");
            refresh();
          }}
          onClose={() => setRemoving(null)}
        />
      ) : null}
    </section>
  );
}
