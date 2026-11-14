import { Suspense } from "react";

import { AdminOnly } from "@/features/admin/common";
import { CatalogPage } from "@/features/admin/CatalogPage";

export const metadata = { title: "Categories and skills · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdminOnly>
        <CatalogPage />
      </AdminOnly>
    </Suspense>
  );
}
