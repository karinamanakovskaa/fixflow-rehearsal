"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DateTimeField } from "@/components/ui/date-field";
import { Field, fieldDescribedBy, Input, Select, Textarea } from "@/components/ui/form-controls";
import { apiFetch } from "@/lib/api";
import { applyFieldErrors, messageFor } from "@/lib/errors";
import { zonedLocalToIso } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import {
  DESCRIPTION_MAX,
  MAX_REQUEST_PHOTOS,
  newRequestSchema,
  photoProblem,
  TITLE_MAX,
  type NewRequestValues,
} from "@/lib/schemas";
import type { Asset, Category, FileOut, Page, Property, RequestDetail } from "@/lib/types";
import { newCommandId } from "@/lib/utils";
import { useSession } from "@/providers/session";
import { PageTitle } from "@/features/dispatcher/common";

export const DRAFT_KEY = "fixflow.newRequestDraft";

type DraftValues = Omit<NewRequestValues, "photos">;

const EMPTY: NewRequestValues = {
  title: "",
  description: "",
  property_id: "",
  category_id: "",
  asset_id: "",
  priority: "NORMAL",
  preferred_start_at: "",
  preferred_end_at: "",
  photos: [],
};

function readDraft(): Partial<DraftValues> {
  try {
    const raw = window.sessionStorage.getItem(DRAFT_KEY);
    return raw ? (JSON.parse(raw) as Partial<DraftValues>) : {};
  } catch {
    return {};
  }
}

function writeDraft(values: DraftValues | null) {
  try {
    if (values) window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(values));
    else window.sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // storage unavailable: the draft just is not kept across reloads
  }
}

interface PendingPhoto {
  file: File;
  commandId: string; // stable: a retry of the same file is not stored twice (API-03)
}

interface FailedUpload extends PendingPhoto {
  message: string;
}

const FIELDS = [
  "title",
  "description",
  "property_id",
  "category_id",
  "asset_id",
  "priority",
  "preferred_start_at",
  "preferred_end_at",
] as const;

/** REQ-01/02, WEB-05: the customer's new request with up to 3 photos. */
export function NewRequestForm() {
  const { orgId, membership } = useSession();
  const router = useRouter();
  const queryClient = useQueryClient();
  const timeZone = membership?.timezone ?? "UTC";
  const submitting = useRef(false);
  const [commandIds] = useState(() => new Map<File, string>());
  const [created, setCreated] = useState<{ id: string; failed: FailedUpload[] } | null>(null);
  const [retrying, setRetrying] = useState(false);

  const {
    register,
    handleSubmit,
    setValue,
    setError,
    reset,
    control,
    formState: { errors, isSubmitting },
  } = useForm<NewRequestValues>({
    resolver: zodResolver(newRequestSchema),
    defaultValues: EMPTY,
  });

  // Restore a draft (e.g. after a reload); keep it while typing (AUTH-04).
  useEffect(() => {
    reset({ ...EMPTY, ...readDraft(), photos: [] });
  }, [reset]);
  const watched = useWatch({ control });
  useEffect(() => {
    const { photos: _photos, ...rest } = watched;
    void _photos;
    writeDraft({ ...EMPTY, ...rest } as DraftValues);
  }, [watched]);

  const propertyId = watched.property_id ?? "";
  const photos = useMemo(() => watched.photos ?? [], [watched.photos]);
  const titleLength = (watched.title ?? "").trim().length;
  const descriptionLength = (watched.description ?? "").trim().length;

  const properties = useQuery({
    queryKey: queryKeys.properties(orgId ?? ""),
    queryFn: ({ signal }) =>
      apiFetch<Page<Property>>("/properties", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId),
  });
  const categories = useQuery({
    queryKey: queryKeys.categories(orgId ?? ""),
    queryFn: ({ signal }) =>
      apiFetch<Page<Category>>("/categories", { orgId, signal, query: { limit: 100 } }),
    enabled: Boolean(orgId),
  });
  const assets = useQuery({
    queryKey: queryKeys.assets(orgId ?? "", propertyId),
    queryFn: ({ signal }) =>
      apiFetch<Page<Asset>>("/assets", {
        orgId,
        signal,
        query: { property_id: propertyId, limit: 100 },
      }),
    enabled: Boolean(orgId && propertyId),
  });
  const usableAssets = (assets.data?.items ?? []).filter((a) => a.status !== "RETIRED");

  const previews = useMemo(
    () =>
      photos.map((file) => ({
        file,
        url: typeof URL.createObjectURL === "function" ? URL.createObjectURL(file) : "",
      })),
    [photos],
  );
  useEffect(
    () => () => previews.forEach((p) => p.url && URL.revokeObjectURL(p.url)),
    [previews],
  );

  const addPhotos = (list: FileList | null) => {
    if (!list) return;
    const next = [...photos];
    for (const file of Array.from(list)) {
      const problem = photoProblem(file);
      if (problem) {
        toast.error(problem);
        continue;
      }
      if (next.length >= MAX_REQUEST_PHOTOS) {
        toast.error(`At most ${MAX_REQUEST_PHOTOS} photos per request`);
        break;
      }
      commandIds.set(file, newCommandId());
      next.push(file);
    }
    setValue("photos", next, { shouldValidate: true });
  };

  const removePhoto = (file: File) => {
    setValue(
      "photos",
      photos.filter((f) => f !== file),
      { shouldValidate: true },
    );
  };

  const upload = async (requestId: string, items: PendingPhoto[]): Promise<FailedUpload[]> => {
    const failed: FailedUpload[] = [];
    for (const item of items) {
      const form = new FormData();
      form.append("file", item.file);
      form.append("kind", "REQUEST");
      form.append("client_command_id", item.commandId);
      try {
        await apiFetch<FileOut>(`/requests/${requestId}/files`, { method: "POST", orgId, body: form });
      } catch (err) {
        failed.push({ ...item, message: messageFor(err) });
      }
    }
    return failed;
  };

  const finish = (requestId: string) => {
    writeDraft(null);
    void queryClient.invalidateQueries({ queryKey: queryKeys.requests(orgId ?? "") });
    toast.success("Request submitted");
    router.push(`/requests/${requestId}`);
  };

  const submitValues = async (values: NewRequestValues) => {
    if (submitting.current || created) return; // double-submit guard (WEB-05)
    submitting.current = true;
    try {
      const body = {
        title: values.title,
        description: values.description,
        property_id: values.property_id,
        category_id: values.category_id,
        asset_id: values.asset_id || null,
        priority: values.priority,
        preferred_start_at: values.preferred_start_at
          ? zonedLocalToIso(values.preferred_start_at, timeZone)
          : null,
        preferred_end_at: values.preferred_end_at
          ? zonedLocalToIso(values.preferred_end_at, timeZone)
          : null,
      };
      let request: RequestDetail;
      try {
        request = await apiFetch<RequestDetail>("/requests", { method: "POST", orgId, body });
      } catch (err) {
        if (!applyFieldErrors(err, setError, FIELDS)) setError("root", { message: messageFor(err) });
        return;
      }
      const failed = await upload(
        request.id,
        values.photos.map((file) => ({
          file,
          commandId: commandIds.get(file) ?? newCommandId(),
        })),
      );
      if (failed.length === 0) {
        finish(request.id);
      } else {
        writeDraft(null);
        setCreated({ id: request.id, failed });
      }
    } finally {
      submitting.current = false;
    }
  };

  const retryUploads = async () => {
    if (!created || retrying) return;
    setRetrying(true);
    const failed = await upload(created.id, created.failed);
    setRetrying(false);
    if (failed.length === 0) finish(created.id);
    else setCreated({ id: created.id, failed });
  };

  if (created) {
    return (
      <Card role="alert" className="flex flex-col gap-3">
        <h1 className="text-xl font-semibold">The request was created, but some photos were not uploaded</h1>
        <ul className="list-disc pl-5 text-sm">
          {created.failed.map((f) => (
            <li key={f.commandId}>
              {f.file.name}: {f.message}
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => void retryUploads()} disabled={retrying}>
            {retrying ? "Uploading…" : "Try uploading again"}
          </Button>
          <Button variant="outline" asChild>
            <Link href={`/requests/${created.id}`}>Open the request without these photos</Link>
          </Button>
        </div>
      </Card>
    );
  }

  const err = (name: keyof NewRequestValues) => errors[name]?.message as string | undefined;
  const busy = isSubmitting;

  return (
    <form
      onSubmit={(e) => void handleSubmit(submitValues)(e)}
      noValidate
      className="flex flex-col gap-5"
      aria-busy={busy}
    >
      <PageTitle>New request</PageTitle>
      <p className="text-sm text-muted-foreground">
        Fields marked <span aria-hidden="true">*</span>
        <span className="sr-only">with an asterisk</span> are required. Times are in {timeZone}.
      </p>

      <Card className="flex flex-col gap-4">
        <Field id="title" label="Title" required error={err("title")} hint={`${titleLength}/${TITLE_MAX}, at least 5 characters`}>
          <Input
            id="title"
            maxLength={TITLE_MAX + 20}
            aria-invalid={Boolean(errors.title)}
            aria-describedby={fieldDescribedBy("title", err("title"), true)}
            {...register("title")}
          />
        </Field>
        <Field
          id="description"
          label="What happened?"
          required
          error={err("description")}
          hint={`${descriptionLength}/${DESCRIPTION_MAX}, at least 20 characters`}
        >
          <Textarea
            id="description"
            rows={5}
            aria-invalid={Boolean(errors.description)}
            aria-describedby={fieldDescribedBy("description", err("description"), true)}
            {...register("description")}
          />
        </Field>
      </Card>

      <Card className="grid gap-4 sm:grid-cols-2">
        <Field id="property_id" label="Property" required error={err("property_id")}>
          <Select
            id="property_id"
            aria-invalid={Boolean(errors.property_id)}
            aria-describedby={fieldDescribedBy("property_id", err("property_id"))}
            {...register("property_id", { onChange: () => setValue("asset_id", "") })}
          >
            <option value="">{properties.isPending ? "Loading…" : "Choose a property"}</option>
            {properties.data?.items.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} — {p.address}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="asset_id" label="Equipment (optional)" error={err("asset_id")}>
          <Select id="asset_id" disabled={!propertyId} {...register("asset_id")}>
            <option value="">{propertyId ? "Not sure / none" : "Choose a property first"}</option>
            {usableAssets.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.code}){a.status === "OUT_OF_SERVICE" ? " — out of service" : ""}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="category_id" label="Category" required error={err("category_id")}>
          <Select
            id="category_id"
            aria-invalid={Boolean(errors.category_id)}
            aria-describedby={fieldDescribedBy("category_id", err("category_id"))}
            {...register("category_id")}
          >
            <option value="">{categories.isPending ? "Loading…" : "Choose a category"}</option>
            {categories.data?.items.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="priority" label="Priority" required error={err("priority")}>
          <Select id="priority" {...register("priority")}>
            <option value="LOW">Low — can wait</option>
            <option value="NORMAL">Normal</option>
            <option value="HIGH">High — urgent</option>
          </Select>
        </Field>
        <Field id="preferred_start_at" label="Preferred time: from (optional)" error={err("preferred_start_at")}>
          <Controller
            control={control}
            name="preferred_start_at"
            render={({ field }) => (
              <DateTimeField
                id="preferred_start_at"
                timeLabel="Preferred time from, hours (24 h)"
                value={field.value ?? ""}
                onChange={field.onChange}
                onBlur={field.onBlur}
                invalid={Boolean(errors.preferred_start_at)}
                describedBy={fieldDescribedBy("preferred_start_at", err("preferred_start_at"))}
              />
            )}
          />
        </Field>
        <Field id="preferred_end_at" label="Preferred time: until (optional)" error={err("preferred_end_at")}>
          <Controller
            control={control}
            name="preferred_end_at"
            render={({ field }) => (
              <DateTimeField
                id="preferred_end_at"
                timeLabel="Preferred time until, hours (24 h)"
                value={field.value ?? ""}
                onChange={field.onChange}
                onBlur={field.onBlur}
                invalid={Boolean(errors.preferred_end_at)}
                describedBy={fieldDescribedBy("preferred_end_at", err("preferred_end_at"))}
              />
            )}
          />
        </Field>
      </Card>

      <Card className="flex flex-col gap-3">
        <Field
          id="photos"
          label={`Photos (optional, up to ${MAX_REQUEST_PHOTOS})`}
          error={err("photos")}
          hint="JPEG, PNG or WebP, up to 10 MB each"
        >
          <label
            htmlFor="photos"
            className="inline-flex w-fit cursor-pointer items-center gap-2 rounded-md border border-dashed px-4 py-2 text-sm focus-within:outline-2 focus-within:outline-ring hover:bg-accent"
          >
            <ImagePlus className="size-4" aria-hidden="true" />
            Add photos ({photos.length}/{MAX_REQUEST_PHOTOS})
            <input
              id="photos"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              className="sr-only"
              disabled={photos.length >= MAX_REQUEST_PHOTOS}
              aria-describedby={fieldDescribedBy("photos", err("photos"), true)}
              onChange={(e) => {
                addPhotos(e.target.files);
                e.target.value = "";
              }}
            />
          </label>
        </Field>
        {previews.length > 0 ? (
          <ul className="flex flex-wrap gap-3">
            {previews.map(({ file, url }) => (
              <li key={commandIds.get(file) ?? file.name} className="relative">
                {url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- local blob preview
                  <img src={url} alt={`Selected photo ${file.name}`} className="size-24 rounded-md border object-cover" />
                ) : (
                  <span className="flex size-24 items-center justify-center rounded-md border text-xs">{file.name}</span>
                )}
                <Button
                  type="button"
                  size="icon"
                  variant="secondary"
                  className="absolute -top-2 -right-2 size-7 rounded-full border"
                  aria-label={`Remove photo ${file.name}`}
                  onClick={() => removePhoto(file)}
                >
                  <X aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
      </Card>

      {errors.root?.message ? (
        <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          {errors.root.message}
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy}>
          {busy ? "Submitting…" : "Submit request"}
        </Button>
        <Button type="button" variant="outline" asChild>
          <Link href="/requests">Cancel</Link>
        </Button>
      </div>
    </form>
  );
}
