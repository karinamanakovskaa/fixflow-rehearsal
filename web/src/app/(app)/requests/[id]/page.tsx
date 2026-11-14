import { Suspense } from "react";

import { RequestDetailView } from "@/features/requests/RequestDetailView";

export const metadata = { title: "Request · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <RequestDetailView />
    </Suspense>
  );
}
