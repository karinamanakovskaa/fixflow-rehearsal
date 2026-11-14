import { Suspense } from "react";

import { AdminOnly } from "@/features/admin/common";
import { StaffPage } from "@/features/admin/StaffPage";

export const metadata = { title: "Staff · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdminOnly>
        <StaffPage />
      </AdminOnly>
    </Suspense>
  );
}
