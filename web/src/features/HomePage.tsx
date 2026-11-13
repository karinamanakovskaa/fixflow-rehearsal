"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Card, CardTitle } from "@/components/ui/card";
import { useSession } from "@/providers/session";

/** Start page by role: customers go to their requests; staff workspaces come in phases 9-10. */
export function HomePage() {
  const { membership } = useSession();
  const router = useRouter();
  const isCustomer = membership?.role === "CUSTOMER";

  useEffect(() => {
    if (isCustomer) router.replace("/requests");
  }, [isCustomer, router]);

  if (!membership || isCustomer) return null;
  return (
    <Card>
      <CardTitle>{membership.organization_name}</CardTitle>
      <p className="mb-3 text-sm">
        You are signed in as <strong>{membership.role.toLowerCase()}</strong>. The dispatcher and
        admin workspaces are not part of this build yet; technicians use the Android app.
      </p>
      <Link href="/requests" className="text-primary underline underline-offset-4">
        Open the request list
      </Link>
    </Card>
  );
}
