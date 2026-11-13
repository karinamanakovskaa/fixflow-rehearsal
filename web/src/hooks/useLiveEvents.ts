"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { apiUrl, SESSION_EXPIRED_EVENT } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";

export type LiveState = "off" | "connecting" | "live" | "reconnecting";

const RECONNECT_MS = 10_000;

/**
 * Live updates (WEB-08, API-06): one EventSource per selected org. Events are only hints;
 * the client refetches the canonical state through TanStack Query:
 * - `ready` / `resync` (also after every reconnect) -> refetch everything of this org;
 * - `request.changed`, `note.created`, `file.added` -> request lists and details;
 * - `notification.created` -> the bell;
 * - `session_ended` -> stop and ask to sign in again.
 */
export function useLiveEvents(orgId: string | null, enabled: boolean): LiveState {
  const queryClient = useQueryClient();
  const [state, setState] = useState<LiveState>("off");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!enabled || !orgId || typeof EventSource === "undefined") {
      setState("off"); // eslint-disable-line react-hooks/set-state-in-effect -- mirrors the inputs
      return;
    }
    setState("connecting");
    const source = new EventSource(apiUrl("/events/stream", { org_id: orgId }), {
      withCredentials: true,
    });
    let timer: ReturnType<typeof setTimeout> | undefined;

    const refetchAll = () => {
      setState("live");
      void queryClient.invalidateQueries({ queryKey: queryKeys.org(orgId) });
    };
    const refetchRequests = () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.requests(orgId) });
    };
    const refetchNotifications = () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.notifications(orgId) });
    };
    const sessionEnded = () => {
      source.close();
      setState("off");
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
    };

    source.addEventListener("ready", refetchAll);
    source.addEventListener("resync", refetchAll);
    source.addEventListener("request.changed", refetchRequests);
    source.addEventListener("note.created", refetchRequests);
    source.addEventListener("file.added", refetchRequests);
    source.addEventListener("notification.created", refetchNotifications);
    source.addEventListener("session_ended", sessionEnded);
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        // The browser gave up (e.g. the API was down): try again later ourselves.
        setState("reconnecting");
        timer = setTimeout(() => setAttempt((n) => n + 1), RECONNECT_MS);
      } else {
        setState("reconnecting"); // the browser reconnects by itself (retry: 3000)
      }
    };

    return () => {
      if (timer) clearTimeout(timer);
      source.close();
    };
  }, [orgId, enabled, attempt, queryClient]);

  return state;
}
