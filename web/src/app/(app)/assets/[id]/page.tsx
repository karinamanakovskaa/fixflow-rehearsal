import { Suspense } from "react";

import { StaffOnly } from "@/features/dispatcher/common";
import { AssetPage } from "@/features/dispatcher/AssetPage";

export const metadata = { title: "Equipment · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <StaffOnly>
        <AssetPage />
      </StaffOnly>
    </Suspense>
  );
}
