import { Suspense } from "react";

import { StaffOnly } from "@/features/dispatcher/common";
import { ScheduleView } from "@/features/dispatcher/ScheduleView";

export const metadata = { title: "Schedule · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <StaffOnly>
        <ScheduleView />
      </StaffOnly>
    </Suspense>
  );
}
