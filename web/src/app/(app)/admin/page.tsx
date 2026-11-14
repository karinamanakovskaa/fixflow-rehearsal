import { Suspense } from "react";

import { AdminOnly } from "@/features/admin/common";
import { SettingsPage } from "@/features/admin/SettingsPage";

export const metadata = { title: "Settings · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <AdminOnly>
        <SettingsPage />
      </AdminOnly>
    </Suspense>
  );
}
