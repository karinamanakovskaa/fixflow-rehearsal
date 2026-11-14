"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, fieldDescribedBy, Select, Textarea } from "@/components/ui/form-controls";
import { apiFetch, fileUrl } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { NOTE_MAX, noteSchema } from "@/lib/schemas";
import type { Note, Page } from "@/lib/types";
import { newCommandId } from "@/lib/utils";

interface Props {
  orgId: string;
  requestId: string;
  canWrite: boolean;
  isCustomer: boolean;
  timeZone: string;
}

/** COMM-01/02: messages of a request. Customers write and see PUBLIC notes only. */
export function Messages({ orgId, requestId, canWrite, isCustomer, timeZone }: Props) {
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const [visibility, setVisibility] = useState<"PUBLIC" | "INTERNAL">("PUBLIC");
  const [error, setError] = useState<string | undefined>();
  // Same id for every retry of this text: a resend after a lost answer is not duplicated.
  const [commandId, setCommandId] = useState(newCommandId);

  const notes = useQuery({
    queryKey: queryKeys.notes(orgId, requestId),
    queryFn: ({ signal }) =>
      apiFetch<Page<Note>>(`/requests/${requestId}/notes`, { orgId, signal, query: { limit: 100 } }),
  });

  const send = useMutation({
    mutationFn: (text: string) =>
      apiFetch<Note>(`/requests/${requestId}/notes`, {
        method: "POST",
        orgId,
        body: { body: text, visibility: isCustomer ? "PUBLIC" : visibility, client_command_id: commandId },
      }),
    onSuccess: () => {
      setBody("");
      setCommandId(newCommandId());
      void queryClient.invalidateQueries({ queryKey: queryKeys.request(orgId, requestId) });
    },
    onError: (err) => setError(messageFor(err)),
  });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (send.isPending) return;
    const parsed = noteSchema.safeParse({ body });
    if (!parsed.success) {
      setError(parsed.error.issues[0].message);
      return;
    }
    setError(undefined);
    send.mutate(parsed.data.body);
  };

  const items = notes.data?.items ?? [];
  return (
    <Card aria-labelledby="messages-title">
      <CardTitle id="messages-title">Messages</CardTitle>
      {notes.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {messageFor(notes.error)}
        </p>
      ) : null}
      {notes.data && items.length === 0 ? <p className="mb-3 text-sm text-muted-foreground">No messages yet.</p> : null}
      <ol className="mb-4 flex flex-col gap-3">
        {items.map((n) => (
          <li key={n.id} className="rounded-md border p-3">
            <p className="mb-1 text-xs text-muted-foreground">
              <span className="font-medium text-foreground">{n.author_name ?? "Someone"}</span> ·{" "}
              {formatDateTime(n.created_at, timeZone)}
              {n.visibility === "INTERNAL" ? " · internal (staff only)" : ""}
            </p>
            <p className="text-sm whitespace-pre-wrap">{n.body}</p>
            {n.attachments.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {n.attachments.map((f) => (
                  <a key={f.id} href={fileUrl(f.content_url, orgId)} target="_blank" rel="noreferrer">
                    {/* eslint-disable-next-line @next/next/no-img-element -- authorized API image */}
                    <img
                      src={fileUrl(f.content_url, orgId)}
                      alt={`Attachment ${f.original_name}`}
                      className="size-20 rounded border object-cover"
                    />
                  </a>
                ))}
              </div>
            ) : null}
          </li>
        ))}
      </ol>
      {canWrite ? (
        <form onSubmit={submit} noValidate className="flex flex-col gap-3">
          <Field id="note-body" label="New message" error={error}>
            <Textarea
              id="note-body"
              rows={3}
              maxLength={NOTE_MAX}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              aria-invalid={Boolean(error)}
              aria-describedby={fieldDescribedBy("note-body", error)}
            />
          </Field>
          <div className="flex flex-wrap items-center gap-2">
            {!isCustomer ? (
              <>
                <label htmlFor="note-visibility" className="text-sm">
                  Visible to
                </label>
                <Select
                  id="note-visibility"
                  className="w-auto"
                  value={visibility}
                  onChange={(e) => setVisibility(e.target.value as "PUBLIC" | "INTERNAL")}
                >
                  <option value="PUBLIC">Everyone incl. customer</option>
                  <option value="INTERNAL">Staff only</option>
                </Select>
              </>
            ) : null}
            <Button type="submit" disabled={send.isPending}>
              {send.isPending ? "Sending…" : "Send message"}
            </Button>
          </div>
        </form>
      ) : null}
    </Card>
  );
}
