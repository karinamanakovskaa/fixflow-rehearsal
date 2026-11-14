import { Suspense } from "react";

import { StaffOnly } from "@/features/dispatcher/common";
import { OverdueQueue } from "@/features/dispatcher/OverdueQueue";

export const metadata = { title: "Overdue queue · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <StaffOnly>
        <OverdueQueue />
      </StaffOnly>
    </Suspense>
  );
}
