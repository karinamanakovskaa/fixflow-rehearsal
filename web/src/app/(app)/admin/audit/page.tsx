import { Suspense } from "react";

import { AdminOnly } from "@/features/admin/common";
import { AuditPage } from "@/features/admin/AuditPage";

export const metadata = { title: "Audit log · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdminOnly>
        <AuditPage />
      </AdminOnly>
    </Suspense>
  );
}
