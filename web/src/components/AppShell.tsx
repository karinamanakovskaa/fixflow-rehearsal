"use client";

import type { ReactNode } from "react";

import { AppHeader } from "@/components/AppHeader";
import { AuthGate } from "@/features/auth/AuthGate";
import { useLiveEvents } from "@/hooks/useLiveEvents";
import { useSession } from "@/providers/session";

function Shell({ children }: { children: ReactNode }) {
  const { orgId, status, sessionExpired } = useSession();
  const live = useLiveEvents(orgId, status === "authenticated" && !sessionExpired);
  return (
    <>
      <AppHeader live={live} />
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        {children}
      </main>
    </>
  );
}

/** Protected layout of every signed-in page (WEB-01). */
export function AppShell({ children }: { children: ReactNode }) {
  return (
    <>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <AuthGate>
        <Shell>{children}</Shell>
      </AuthGate>
    </>
  );
}
