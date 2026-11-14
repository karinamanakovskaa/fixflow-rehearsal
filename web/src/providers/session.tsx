"use client";

import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { ApiError, apiFetch, SESSION_EXPIRED_EVENT } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import type { Me, Membership } from "@/lib/types";

export const ORG_STORAGE_KEY = "fixflow.orgId";

export type SessionStatus = "loading" | "authenticated" | "anonymous" | "error";

export interface SessionValue {
  status: SessionStatus;
  me: Me | null;
  error: ApiError | null;
  /** Selected organization; every org-scoped call sends it as X-Org-Id. */
  orgId: string | null;
  membership: Membership | null;
  /** True after a 401 while the user was signed in: the re-login dialog is shown. */
  sessionExpired: boolean;
  switchOrg: (orgId: string) => void;
  logout: () => Promise<void>;
  /** After signing in (login page or the re-login dialog). */
  signedIn: (me: Me) => void;
  retry: () => void;
}

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionProvider>");
  return value;
}

/** The selected org id; throws if used outside an authenticated area. */
export function useOrgId(): string {
  const { orgId } = useSession();
  if (!orgId) throw new Error("No organization selected");
  return orgId;
}

function readStoredOrg(): string | null {
  try {
    return window.localStorage.getItem(ORG_STORAGE_KEY);
  } catch {
    return null;
  }
}

function storeOrg(orgId: string) {
  try {
    window.localStorage.setItem(ORG_STORAGE_KEY, orgId);
  } catch {
    // Storage may be blocked (private mode); the choice then lasts for this tab only.
  }
}

/**
 * Drops every cached query of every organization (WEB-07): after a switch nothing of the
 * previous org can be shown, even for a moment. The current user (`me`) is kept.
 */
export function clearOrgCache(client: QueryClient) {
  void client.cancelQueries({ queryKey: ["org"] });
  client.removeQueries({ queryKey: ["org"] });
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [storedOrg, setStoredOrg] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const wasAuthenticated = useRef(false);

  useEffect(() => {
    // Read after mount: localStorage does not exist during the server render.
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time sync from storage
    setStoredOrg(readStoredOrg());
  }, []);

  const meQuery = useQuery({
    queryKey: queryKeys.me,
    queryFn: ({ signal }) => apiFetch<Me>("/me", { signal, quiet401: true }),
    retry: false,
    staleTime: 60_000,
  });

  const me = meQuery.data ?? null;
  const error = meQuery.error instanceof ApiError ? meQuery.error : null;

  useEffect(() => {
    if (me) wasAuthenticated.current = true;
  }, [me]);

  // A 401 anywhere while signed in -> ask to sign in again on top of the current page.
  useEffect(() => {
    const onExpired = () => {
      if (wasAuthenticated.current) setSessionExpired(true);
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, []);

  useEffect(() => {
    // /me itself answered 401 on a background refetch while signed in.
    if (error?.status === 401 && wasAuthenticated.current) setSessionExpired(true);
  }, [error]);

  let status: SessionStatus;
  if (me) status = "authenticated";
  else if (meQuery.isPending) status = "loading";
  else if (error?.status === 401) status = "anonymous";
  else status = "error";

  const membership = useMemo(() => {
    if (!me || me.memberships.length === 0) return null;
    return me.memberships.find((m) => m.organization_id === storedOrg) ?? me.memberships[0];
  }, [me, storedOrg]);

  const switchOrg = useCallback(
    (orgId: string) => {
      clearOrgCache(queryClient);
      storeOrg(orgId);
      setStoredOrg(orgId);
      router.push("/");
    },
    [queryClient, router],
  );

  const logout = useCallback(async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST", quiet401: true });
    } catch {
      // Already signed out or offline: the local state is cleared anyway.
    }
    wasAuthenticated.current = false;
    setSessionExpired(false);
    queryClient.clear();
    router.replace("/login");
  }, [queryClient, router]);

  const signedIn = useCallback(
    (next: Me) => {
      const previous = queryClient.getQueryData<Me>(queryKeys.me);
      if (previous && previous.user.id !== next.user.id) {
        // Another person signed in: nothing of the previous user may stay in the cache.
        queryClient.clear();
      }
      queryClient.setQueryData(queryKeys.me, next);
      wasAuthenticated.current = true;
      setSessionExpired(false);
      void queryClient.invalidateQueries({ queryKey: ["org"] });
    },
    [queryClient],
  );

  const retry = useCallback(() => void meQuery.refetch(), [meQuery]);

  const value: SessionValue = {
    status,
    me,
    error,
    orgId: membership?.organization_id ?? null,
    membership,
    sessionExpired,
    switchOrg,
    logout,
    signedIn,
    retry,
  };
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

/** For tests: provide a ready session without calling the API. */
export function SessionTestProvider({
  value,
  children,
}: {
  value: Partial<SessionValue> & Pick<SessionValue, "status">;
  children: ReactNode;
}) {
  const full: SessionValue = {
    me: null,
    error: null,
    orgId: null,
    membership: null,
    sessionExpired: false,
    switchOrg: () => {},
    logout: async () => {},
    signedIn: () => {},
    retry: () => {},
    ...value,
  };
  return <SessionContext.Provider value={full}>{children}</SessionContext.Provider>;
}
