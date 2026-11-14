import { Suspense } from "react";

import { StaffOnly } from "@/features/dispatcher/common";
import { PropertyPage } from "@/features/dispatcher/Properties";

export const metadata = { title: "Property · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <StaffOnly>
        <PropertyPage />
      </StaffOnly>
    </Suspense>
  );
}
