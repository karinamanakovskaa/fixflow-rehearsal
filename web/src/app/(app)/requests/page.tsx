import { Suspense } from "react";

import { RequestsPage } from "@/features/requests/RequestsPage";

export const metadata = { title: "Requests · FixFlow" };

export default function Page() {
  return (
    <Suspense fallback={null}>
      <RequestsPage />
    </Suspense>
  );
}
