import { Suspense } from "react";

import { AdminOnly } from "@/features/admin/common";
import { InventoryPage } from "@/features/admin/InventoryPage";

export const metadata = { title: "Inventory · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdminOnly>
        <InventoryPage />
      </AdminOnly>
    </Suspense>
  );
}
