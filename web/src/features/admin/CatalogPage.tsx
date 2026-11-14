"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardTitle, Skeleton } from "@/components/ui/card";
import { Field, fieldDescribedBy, Input, Textarea } from "@/components/ui/form-controls";
import { ErrorCard, PageTitle } from "@/features/dispatcher/common";
import { apiFetch } from "@/lib/api";
import { formatMinutes } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { AdminCategory, Page, Skill } from "@/lib/types";
import { useSession } from "@/providers/session";

import { ConfirmDialog, FormError, serverErrorToFields } from "./common";

/** ORG-03, SCHED-01: technician skills and service categories with required skills. */
export function CatalogPage() {
  const { orgId } = useSession();
  const skills = useQuery({
    queryKey: queryKeys.skills(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<Page<Skill>>("/admin/skills", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId),
  });
  if (!orgId) return null;
  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Categories and skills</PageTitle>
      <Skills orgId={orgId} query={skills} />
      <Categories orgId={orgId} skills={skills.data?.items ?? []} />
    </div>
  );
}

const skillSchema = z.object({ name: z.string().trim().min(1, "Enter a name.").max(80, "At most 80 characters.") });
type SkillValues = z.infer<typeof skillSchema>;

function SkillForm({ orgId, skill, onDone }: { orgId: string; skill: Skill | null; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<SkillValues>({ resolver: zodResolver(skillSchema), defaultValues: { name: skill?.name ?? "" } });
  const id = skill ? `skill-name-${skill.id}` : "skill-name-new";
  const onSubmit = async (values: SkillValues) => {
    setFormError(null);
    try {
      await apiFetch<Skill>(skill ? `/admin/skills/${skill.id}` : "/admin/skills", {
        method: skill ? "PATCH" : "POST",
        orgId,
        body: values,
      });
      toast.success(skill ? "Skill renamed" : `Skill “${values.name}” added`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.skills(orgId) });
      reset({ name: skill ? values.name : "" });
      onDone();
    } catch (err) {
      setFormError(serverErrorToFields(err, setError, ["name"]));
    }
  };
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-wrap items-start gap-2">
      <div className="min-w-48 flex-1">
        <Field id={id} label={skill ? "New name" : "New skill"} error={errors.name?.message}>
          <Input id={id} aria-invalid={Boolean(errors.name)} aria-describedby={fieldDescribedBy(id, errors.name?.message)} {...register("name")} />
        </Field>
      </div>
      <Button type="submit" className="mt-7" disabled={isSubmitting}>
        {skill ? "Save" : "Add skill"}
      </Button>
      {skill ? (
        <Button type="button" variant="outline" className="mt-7" onClick={onDone}>
          Cancel
        </Button>
      ) : null}
      <div className="w-full">
        <FormError message={formError} />
      </div>
    </form>
  );
}

function Skills({ orgId, query }: { orgId: string; query: UseQueryResult<Page<Skill>> }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [toggling, setToggling] = useState<Skill | null>(null);
  return (
    <Card>
      <CardTitle>Skills</CardTitle>
      <div className="mb-3">
        <SkillForm orgId={orgId} skill={null} onDone={() => undefined} />
      </div>
      {query.isPending ? <Skeleton className="h-20" /> : null}
      {query.isError ? <ErrorCard error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data && query.data.items.length === 0 ? <p className="text-sm">No skills yet.</p> : null}
      {query.data && query.data.items.length > 0 ? (
        <ul className="flex flex-col divide-y rounded-md border" aria-label="Skills">
          {query.data.items.map((s) => (
            <li key={s.id} className="flex flex-col gap-2 px-3 py-2">
              {editing === s.id ? (
                <SkillForm orgId={orgId} skill={s} onDone={() => setEditing(null)} />
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="flex items-center gap-2">
                    {s.name}
                    {!s.is_active ? <Badge>Inactive</Badge> : null}
                  </span>
                  <span className="flex gap-2">
                    <Button variant="outline" size="sm" onClick={() => setEditing(s.id)}>
                      Rename
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => setToggling(s)}>
                      {s.is_active ? "Deactivate" : "Activate"}
                    </Button>
                  </span>
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {toggling ? (
        <ConfirmDialog
          title={toggling.is_active ? `Deactivate “${toggling.name}”?` : `Activate “${toggling.name}”?`}
          destructive={toggling.is_active}
          description={
            <p>
              {toggling.is_active
                ? "The skill stays on technicians and categories that already use it, but cannot be chosen for new ones."
                : "The skill can be chosen for technicians and categories again."}
            </p>
          }
          confirmLabel={toggling.is_active ? "Deactivate" : "Activate"}
          onConfirm={async () => {
            await apiFetch<Skill>(`/admin/skills/${toggling.id}`, { method: "PATCH", orgId, body: { is_active: !toggling.is_active } });
            toast.success("Saved");
            void queryClient.invalidateQueries({ queryKey: queryKeys.skills(orgId) });
          }}
          onClose={() => setToggling(null)}
        />
      ) : null}
    </Card>
  );
}

const categorySchema = z.object({
  name: z.string().trim().min(1, "Enter a name.").max(80, "At most 80 characters."),
  description: z.string().max(2000, "At most 2000 characters."),
  default_duration_minutes: z.coerce
    .number({ message: "Enter a number of minutes." })
    .int("Whole minutes only.")
    .min(30, "At least 30 minutes.")
    .max(1440, "At most 1440 minutes (24 h)."),
  required_skill_ids: z.array(z.string()),
});
type CategoryInput = z.input<typeof categorySchema>;
type CategoryValues = z.output<typeof categorySchema>;

function CategoryForm({
  orgId,
  category,
  skills,
  onDone,
}: {
  orgId: string;
  category: AdminCategory | null;
  skills: Skill[];
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<CategoryInput, unknown, CategoryValues>({
    resolver: zodResolver(categorySchema),
    defaultValues: {
      name: category?.name ?? "",
      description: category?.description ?? "",
      default_duration_minutes: category?.default_duration_minutes ?? 60,
      required_skill_ids: category?.required_skill_ids ?? [],
    },
  });
  const p = category ? `cat-${category.id}` : "cat-new";
  const choosable = skills.filter((s) => s.is_active || category?.required_skill_ids.includes(s.id));
  const onSubmit = async (values: CategoryValues) => {
    setFormError(null);
    try {
      await apiFetch<AdminCategory>(category ? `/admin/categories/${category.id}` : "/admin/categories", {
        method: category ? "PATCH" : "POST",
        orgId,
        body: values,
      });
      toast.success(category ? "Category saved" : `Category “${values.name}” created`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminCategories(orgId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.categories(orgId) });
      onDone();
    } catch (err) {
      setFormError(serverErrorToFields(err, setError, ["name", "description", "default_duration_minutes", "required_skill_ids"]));
    }
  };
  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="flex flex-col gap-3">
      <Field id={`${p}-name`} label="Name" required error={errors.name?.message}>
        <Input id={`${p}-name`} aria-invalid={Boolean(errors.name)} aria-describedby={fieldDescribedBy(`${p}-name`, errors.name?.message)} {...register("name")} />
      </Field>
      <Field id={`${p}-description`} label="Description (optional)" error={errors.description?.message}>
        <Textarea
          id={`${p}-description`}
          rows={2}
          aria-invalid={Boolean(errors.description)}
          aria-describedby={fieldDescribedBy(`${p}-description`, errors.description?.message)}
          {...register("description")}
        />
      </Field>
      <Field id={`${p}-duration`} label="Default visit length, minutes" required error={errors.default_duration_minutes?.message} hint="30 to 1440 minutes.">
        <Input
          id={`${p}-duration`}
          type="number"
          inputMode="numeric"
          min={30}
          max={1440}
          step={1}
          className="w-36"
          aria-invalid={Boolean(errors.default_duration_minutes)}
          aria-describedby={fieldDescribedBy(`${p}-duration`, errors.default_duration_minutes?.message, true)}
          {...register("default_duration_minutes")}
        />
      </Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">Required skills (a technician needs all of them)</legend>
        {choosable.length === 0 ? <p className="text-sm text-muted-foreground">No skills yet.</p> : null}
        <div className="flex flex-wrap gap-3">
          {choosable.map((s) => (
            <label key={s.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" value={s.id} {...register("required_skill_ids")} />
              {s.name}
            </label>
          ))}
        </div>
        {errors.required_skill_ids?.message ? (
          <p role="alert" className="text-sm text-destructive">
            {errors.required_skill_ids.message}
          </p>
        ) : null}
      </fieldset>
      <FormError message={formError} />
      <div className="flex gap-2">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : category ? "Save category" : "Create category"}
        </Button>
        <Button type="button" variant="outline" disabled={isSubmitting} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function Categories({ orgId, skills }: { orgId: string; skills: Skill[] }) {
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [toggling, setToggling] = useState<AdminCategory | null>(null);
  const list = useQuery({
    queryKey: queryKeys.adminCategories(orgId),
    queryFn: ({ signal }) => apiFetch<Page<AdminCategory>>("/admin/categories", { orgId, signal, query: { limit: 100 } }),
  });
  const skillName = (id: string) => skills.find((s) => s.id === id)?.name ?? "Unknown skill";
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <CardTitle className="mb-0">Service categories</CardTitle>
        {!creating ? (
          <Button onClick={() => setCreating(true)}>
            <Plus aria-hidden="true" />
            New category
          </Button>
        ) : null}
      </div>
      {creating ? (
        <div className="mb-4 rounded-md border p-4">
          <CategoryForm orgId={orgId} category={null} skills={skills} onDone={() => setCreating(false)} />
        </div>
      ) : null}
      {list.isPending ? <Skeleton className="h-24" /> : null}
      {list.isError ? <ErrorCard error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.data && list.data.items.length === 0 ? <p className="text-sm">No categories yet.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label="Categories">
          {list.data.items.map((c) => (
            <li key={c.id} className="rounded-md border p-3">
              {editing === c.id ? (
                <CategoryForm orgId={orgId} category={c} skills={skills} onDone={() => setEditing(null)} />
              ) : (
                <div className="flex flex-col gap-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-2 font-medium">
                      {c.name}
                      {!c.is_active ? <Badge>Inactive</Badge> : null}
                    </span>
                    <span className="flex gap-2">
                      <Button variant="outline" size="sm" onClick={() => setEditing(c.id)}>
                        Edit
                      </Button>
                      <Button variant="outline" size="sm" onClick={() => setToggling(c)}>
                        {c.is_active ? "Deactivate" : "Activate"}
                      </Button>
                    </span>
                  </div>
                  {c.description ? <p className="text-sm text-muted-foreground">{c.description}</p> : null}
                  <p className="text-sm">
                    Default visit: {formatMinutes(c.default_duration_minutes)} · Required skills:{" "}
                    {c.required_skill_ids.length ? c.required_skill_ids.map(skillName).join(", ") : "none"}
                  </p>
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {toggling ? (
        <ConfirmDialog
          title={toggling.is_active ? `Deactivate “${toggling.name}”?` : `Activate “${toggling.name}”?`}
          destructive={toggling.is_active}
          description={
            <p>
              {toggling.is_active
                ? "Customers cannot choose it for new requests and plans cannot use it. Existing requests keep it."
                : "The category becomes available for new requests again."}
            </p>
          }
          confirmLabel={toggling.is_active ? "Deactivate" : "Activate"}
          onConfirm={async () => {
            await apiFetch<AdminCategory>(`/admin/categories/${toggling.id}`, { method: "PATCH", orgId, body: { is_active: !toggling.is_active } });
            toast.success("Saved");
            void queryClient.invalidateQueries({ queryKey: queryKeys.adminCategories(orgId) });
            void queryClient.invalidateQueries({ queryKey: queryKeys.categories(orgId) });
          }}
          onClose={() => setToggling(null)}
        />
      ) : null}
    </Card>
  );
}
