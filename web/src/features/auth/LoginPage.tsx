"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { Card } from "@/components/ui/card";
import type { Me } from "@/lib/types";
import { useSession } from "@/providers/session";

import { LoginForm } from "./LoginForm";

/** Only same-site paths: `?next=//evil.example` must not become an open redirect. */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/";
  return next;
}

export function LoginPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { status, signedIn } = useSession();
  const next = safeNext(params.get("next"));

  useEffect(() => {
    if (status === "authenticated") router.replace(next);
  }, [status, router, next]);

  const onSuccess = (me: Me) => {
    signedIn(me);
    router.replace(next);
  };

  return (
    <Card className="w-full max-w-sm">
      <h1 className="mb-1 text-2xl font-semibold tracking-tight">Sign in to FixFlow</h1>
      <p className="mb-6 text-sm text-muted-foreground">Field-service requests and maintenance</p>
      <LoginForm onSuccess={onSuccess} />
    </Card>
  );
}
