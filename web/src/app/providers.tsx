"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Toaster } from "sonner";

import { SessionExpiredDialog } from "@/features/auth/SessionExpiredDialog";
import { ApiError } from "@/lib/api";
import { SessionProvider } from "@/providers/session";

/** Retry only what may succeed on its own: network trouble and 5xx, at most twice. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= 2) return false;
  if (!(error instanceof ApiError)) return false;
  return error.status === 0 || error.status >= 500;
}

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: shouldRetry, staleTime: 10_000 },
      mutations: { retry: false },
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  // One client per browser tab; created lazily so it is not shared between requests on the server.
  const [queryClient] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <SessionProvider>
        {children}
        <SessionExpiredDialog />
      </SessionProvider>
      <Toaster richColors closeButton position="top-right" />
    </QueryClientProvider>
  );
}
