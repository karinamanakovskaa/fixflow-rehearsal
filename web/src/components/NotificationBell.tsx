"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useRouter } from "next/navigation";
import { Popover } from "radix-ui";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { Notification, NotificationPage } from "@/lib/types";
import { cn } from "@/lib/utils";

/** COMM-03: stored notifications of the current user in the selected org. */
export function NotificationBell({ orgId, timeZone }: { orgId: string; timeZone: string }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const key = queryKeys.notifications(orgId);

  const { data, isPending, isError, error } = useQuery({
    queryKey: key,
    queryFn: ({ signal }) =>
      apiFetch<NotificationPage>("/notifications", { orgId, signal, query: { limit: 15 } }),
  });

  const markRead = useMutation({
    mutationFn: (id: string) =>
      apiFetch<Notification>(`/notifications/${id}/read`, { method: "POST", orgId }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: key }),
    onError: (err) => toast.error(messageFor(err)),
  });
  const markAll = useMutation({
    mutationFn: () => apiFetch("/notifications/read-all", { method: "POST", orgId }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: key }),
    onError: (err) => toast.error(messageFor(err)),
  });

  const unread = data?.unread_count ?? 0;
  const open_ = (n: Notification) => {
    if (!n.read_at) markRead.mutate(n.id);
    setOpen(false);
    if (n.request_id) router.push(`/requests/${n.request_id}`);
  };

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="relative"
          aria-label={unread > 0 ? `Notifications, ${unread} unread` : "Notifications"}
        >
          <Bell aria-hidden="true" />
          {unread > 0 ? (
            <span
              aria-hidden="true"
              className="absolute -top-0.5 -right-0.5 min-w-5 rounded-full bg-destructive px-1 text-center text-xs font-semibold text-destructive-foreground"
            >
              {unread > 99 ? "99+" : unread}
            </span>
          ) : null}
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={8}
          className="z-50 w-[min(24rem,calc(100vw-1rem))] rounded-lg border bg-popover p-2 text-popover-foreground shadow-lg"
        >
          <div className="flex items-center justify-between gap-2 px-2 py-1">
            <h2 className="font-semibold">Notifications</h2>
            <Button
              variant="link"
              size="sm"
              disabled={unread === 0 || markAll.isPending}
              onClick={() => markAll.mutate()}
            >
              Mark all as read
            </Button>
          </div>
          {isPending ? <p className="p-2 text-sm text-muted-foreground">Loading…</p> : null}
          {isError ? (
            <p role="alert" className="p-2 text-sm text-destructive">
              {messageFor(error)}
            </p>
          ) : null}
          {data && data.items.length === 0 ? (
            <p className="p-2 text-sm text-muted-foreground">No notifications yet.</p>
          ) : null}
          <ul className="max-h-96 overflow-y-auto">
            {data?.items.map((n) => (
              <li key={n.id}>
                <button
                  type="button"
                  onClick={() => open_(n)}
                  className={cn(
                    "flex w-full flex-col items-start gap-0.5 rounded-md px-2 py-2 text-left text-sm hover:bg-accent",
                    !n.read_at && "font-medium",
                  )}
                >
                  <span className="flex items-center gap-2">
                    {!n.read_at ? (
                      <span className="rounded bg-primary px-1.5 text-xs text-primary-foreground">New</span>
                    ) : null}
                    {n.title}
                  </span>
                  <span className="text-xs font-normal text-muted-foreground">
                    {formatDateTime(n.created_at, timeZone)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
