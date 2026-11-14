"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Card, CardTitle } from "@/components/ui/card";
import { isStaff } from "@/features/dispatcher/common";
import { Overview } from "@/features/dispatcher/Overview";
import { useSession } from "@/providers/session";

/** Start page by role: customers go to their requests, staff see the overview (WEB-03). */
export function HomePage() {
  const { membership } = useSession();
  const router = useRouter();
  const isCustomer = membership?.role === "CUSTOMER";

  useEffect(() => {
    if (isCustomer) router.replace("/requests");
  }, [isCustomer, router]);

  if (!membership || isCustomer) return null;
  if (isStaff(membership.role)) return <Overview />;
  return (
    <Card>
      <CardTitle>{membership.organization_name}</CardTitle>
      <p className="text-sm">
        You are signed in as a technician. Technicians work in the FixFlow Android app: your visits,
        notes, photos and materials are there.
      </p>
    </Card>
  );
}
