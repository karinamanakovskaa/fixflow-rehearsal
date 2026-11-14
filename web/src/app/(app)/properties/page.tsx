import { Suspense } from "react";

import { StaffOnly } from "@/features/dispatcher/common";
import { PropertiesPage } from "@/features/dispatcher/Properties";

export const metadata = { title: "Properties · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <StaffOnly>
        <PropertiesPage />
      </StaffOnly>
    </Suspense>
  );
}
