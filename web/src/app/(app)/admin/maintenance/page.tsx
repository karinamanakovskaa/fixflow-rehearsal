import { Suspense } from "react";

import { AdminOnly } from "@/features/admin/common";
import { MaintenancePage } from "@/features/admin/MaintenancePage";

export const metadata = { title: "Maintenance plans · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdminOnly>
        <MaintenancePage />
      </AdminOnly>
    </Suspense>
  );
}
