"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardTitle, Skeleton } from "@/components/ui/card";
import { messageFor } from "@/lib/errors";
import type { Role } from "@/lib/types";
import { useSession } from "@/providers/session";

/**
 * Protected area (WEB-01). Only a convenience for the user: the server checks the session,
 * the organization and the role on every request anyway (ROLE-04).
 */
export function AuthGate({ children, roles }: { children: ReactNode; roles?: readonly Role[] }) {
  const session = useSession();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (session.status === "anonymous") {
      router.replace(`/login?next=${encodeURIComponent(pathname || "/")}`);
    }
  }, [session.status, router, pathname]);

  if (session.status === "loading") {
    return (
      <div className="flex flex-col gap-3 p-6" aria-busy="true" aria-label="Loading">
        <Skeleton className="h-8 w-1/3" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (session.status === "anonymous") {
    return <p className="p-6 text-muted-foreground">Redirecting to sign in…</p>;
  }
  if (session.status === "error") {
    return (
      <Card className="m-6" role="alert">
        <CardTitle>Cannot load your account</CardTitle>
        <p className="mb-4 text-sm">{messageFor(session.error)}</p>
        <Button onClick={session.retry}>Try again</Button>
      </Card>
    );
  }
  if (!session.membership) {
    return (
      <Card className="m-6" role="alert">
        <CardTitle>No organization</CardTitle>
        <p className="text-sm">Your account is not an active member of any organization.</p>
      </Card>
    );
  }
  if (roles && !roles.includes(session.membership.role)) {
    return (
      <Card className="m-6" role="alert">
        <CardTitle>No access</CardTitle>
        <p className="text-sm">
          This page is not available for your role ({session.membership.role.toLowerCase()}) in{" "}
          {session.membership.organization_name}.
        </p>
      </Card>
    );
  }
  return <>{children}</>;
}
