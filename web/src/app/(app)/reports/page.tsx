import { Suspense } from "react";

import { StaffOnly } from "@/features/dispatcher/common";
import { ReportsPage } from "@/features/dispatcher/ReportsPage";

export const metadata = { title: "Reports · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <StaffOnly>
        <ReportsPage />
      </StaffOnly>
    </Suspense>
  );
}
