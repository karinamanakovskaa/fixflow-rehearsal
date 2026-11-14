"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, fieldDescribedBy, Input, Select, Textarea } from "@/components/ui/form-controls";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { PRIORITY_LABELS } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { NOTE_MAX, REASON_MAX, reasonSchema } from "@/lib/schemas";
import type { Category, Note, Page, Priority, RequestDetail, RequestListItem } from "@/lib/types";
import { newCommandId } from "@/lib/utils";

interface Props {
  orgId: string;
  request: RequestDetail;
  canTriage: boolean;
  canMarkDuplicate: boolean;
  canAddNote: boolean;
  onChanged: (fresh: RequestDetail) => void;
}

/** REQ-03: category/priority with a reason, duplicate link, internal triage notes. */
export function TriagePanel({ orgId, request, canTriage, canMarkDuplicate, canAddNote, onChanged }: Props) {
  if (!canTriage && !canMarkDuplicate && !canAddNote) return null;
  return (
    <Card aria-labelledby="triage-title">
      <CardTitle id="triage-title">Triage</CardTitle>
      <div className="flex flex-col gap-6">
        {canTriage ? <TriageForm orgId={orgId} request={request} onChanged={onChanged} /> : null}
        {canMarkDuplicate ? <DuplicateForm orgId={orgId} request={request} onChanged={onChanged} /> : null}
        {canAddNote ? <TriageNoteForm orgId={orgId} requestId={request.id} /> : null}
      </div>
    </Card>
  );
}

export function TriageForm({
  orgId,
  request,
  onChanged,
}: {
  orgId: string;
  request: RequestDetail;
  onChanged: (fresh: RequestDetail) => void;
}) {
  const categories = useQuery({
    queryKey: queryKeys.categories(orgId),
    queryFn: ({ signal }) => apiFetch<Page<Category>>("/categories", { orgId, signal, query: { limit: 100 } }),
  });
  const [categoryId, setCategoryId] = useState(request.category.id);
  const [priority, setPriority] = useState<Priority>(request.priority);
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const changed = categoryId !== request.category.id || priority !== request.priority;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pending) return;
    const next: Record<string, string> = {};
    if (!changed) next.form = "Choose a different category or priority first.";
    const parsed = reasonSchema.safeParse(reason);
    if (!parsed.success) next.reason = parsed.error.issues[0].message;
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setPending(true);
    try {
      const fresh = await apiFetch<RequestDetail>(`/requests/${request.id}/triage`, {
        method: "PATCH",
        orgId,
        body: {
          category_id: categoryId !== request.category.id ? categoryId : undefined,
          priority: priority !== request.priority ? priority : undefined,
          reason: reason.trim(),
        },
      });
      setReason("");
      toast.success("Triage saved");
      onChanged(fresh);
    } catch (err) {
      setErrors({ form: messageFor(err) });
    } finally {
      setPending(false);
    }
  };

  // The current category stays selectable even if it was switched off meanwhile.
  const options = categories.data?.items ?? [];
  const withCurrent = options.some((c) => c.id === request.category.id)
    ? options
    : [{ id: request.category.id, name: request.category.name, description: "", default_duration_minutes: 60 }, ...options];

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-3" aria-label="Category and priority">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="triage-category" label="Category">
          <Select id="triage-category" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
            {withCurrent.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="triage-priority" label="Priority">
          <Select id="triage-priority" value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
            {Object.entries(PRIORITY_LABELS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field id="triage-reason" label="Reason for the change" required error={errors.reason} hint="Kept in the history and the audit log.">
        <Textarea
          id="triage-reason"
          rows={2}
          maxLength={REASON_MAX}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          aria-invalid={Boolean(errors.reason)}
          aria-describedby={fieldDescribedBy("triage-reason", errors.reason, true)}
        />
      </Field>
      {errors.form ? (
        <p role="alert" className="text-sm text-destructive">
          {errors.form}
        </p>
      ) : null}
      <div>
        <Button type="submit" disabled={pending}>
          {pending ? "Saving…" : "Save category and priority"}
        </Button>
      </div>
    </form>
  );
}

function DuplicateForm({
  orgId,
  request,
  onChanged,
}: {
  orgId: string;
  request: RequestDetail;
  onChanged: (fresh: RequestDetail) => void;
}) {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [originalId, setOriginalId] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);
  const params = { q, limit: 10, sort: "-created_at" };
  const results = useQuery({
    queryKey: queryKeys.requestList(orgId, { ...params, purpose: "duplicate" }),
    queryFn: ({ signal }) => apiFetch<Page<RequestListItem>>("/requests", { orgId, signal, query: params }),
    enabled: q.length > 0,
  });
  const options = (results.data?.items ?? []).filter((r) => r.id !== request.id);

  const submit = async () => {
    if (!originalId) {
      setError("Choose the original request");
      return;
    }
    setPending(true);
    setError(undefined);
    try {
      const fresh = await apiFetch<RequestDetail>(`/requests/${request.id}/duplicate`, {
        method: "POST",
        orgId,
        body: { duplicate_of_id: originalId, reason: reason.trim() || undefined },
      });
      toast.success("Marked as a duplicate");
      setOriginalId("");
      setReason("");
      onChanged(fresh);
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="flex flex-col gap-3" role="group" aria-labelledby="dup-title">
      <h3 id="dup-title" className="text-sm font-semibold">
        {request.duplicate_of ? "Duplicate of another request" : "Mark as a duplicate"}
      </h3>
      <form
        className="flex flex-wrap items-end gap-2"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(search.trim());
        }}
      >
        <Field id="dup-search" label="Find the original request (number, title or address)">
          <Input id="dup-search" className="w-72" maxLength={100} value={search} onChange={(e) => setSearch(e.target.value)} />
        </Field>
        <Button type="submit" variant="secondary">
          Find
        </Button>
      </form>
      {q && results.data ? (
        options.length === 0 ? (
          <p className="text-sm">Nothing found.</p>
        ) : (
          <fieldset className="flex flex-col gap-1">
            <legend className="mb-1 text-sm font-medium">Original request</legend>
            {options.map((r) => (
              <label key={r.id} className="flex items-start gap-2 text-sm">
                <input
                  type="radio"
                  name="duplicate-of"
                  value={r.id}
                  checked={originalId === r.id}
                  onChange={() => setOriginalId(r.id)}
                  className="mt-1"
                />
                <span>
                  #{r.id.slice(0, 8)} {r.title} · {r.property.name}
                </span>
              </label>
            ))}
          </fieldset>
        )
      ) : null}
      {originalId ? (
        <>
          <Field id="dup-reason" label="Comment (optional)">
            <Textarea id="dup-reason" rows={2} maxLength={REASON_MAX} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <div>
            <Button variant="outline" disabled={pending} onClick={() => void submit()}>
              {pending ? "Saving…" : "Mark as duplicate"}
            </Button>
          </div>
        </>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function TriageNoteForm({ orgId, requestId }: { orgId: string; requestId: string }) {
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);
  const [commandId, setCommandId] = useState(newCommandId);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pending) return;
    if (!body.trim()) {
      setError("Write a note");
      return;
    }
    setPending(true);
    setError(undefined);
    try {
      await apiFetch<Note>(`/requests/${requestId}/triage-notes`, {
        method: "POST",
        orgId,
        body: { body: body.trim(), client_command_id: commandId },
      });
      setBody("");
      setCommandId(newCommandId());
      toast.success("Internal note added");
      void queryClient.invalidateQueries({ queryKey: queryKeys.notes(orgId, requestId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, requestId) });
    } catch (err) {
      // The same command id is kept: sending again cannot create a second note.
      setError(messageFor(err));
    } finally {
      setPending(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-2" aria-label="Internal triage note">
      <Field id="triage-note" label="Internal triage note" error={error} hint="Only staff see it.">
        <Textarea
          id="triage-note"
          rows={2}
          maxLength={NOTE_MAX}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          aria-invalid={Boolean(error)}
          aria-describedby={fieldDescribedBy("triage-note", error, true)}
        />
      </Field>
      <div>
        <Button type="submit" variant="outline" disabled={pending}>
          {pending ? "Saving…" : "Add note"}
        </Button>
      </div>
    </form>
  );
}
