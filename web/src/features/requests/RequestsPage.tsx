"use client";

import { isStaff } from "@/features/dispatcher/common";
import { StaffRequestList } from "@/features/dispatcher/StaffRequestList";
import { useSession } from "@/providers/session";

import { RequestList } from "./RequestList";

/** Customers (and technicians) get their own list; dispatchers and admins the full one. */
export function RequestsPage() {
  const { membership } = useSession();
  return isStaff(membership?.role) ? <StaffRequestList /> : <RequestList />;
}
