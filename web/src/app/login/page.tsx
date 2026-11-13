import { Suspense } from "react";

import { ApiStatus } from "@/components/ApiStatus";
import { LoginPage } from "@/features/auth/LoginPage";

export const metadata = { title: "Sign in · FixFlow" };

export default function Page() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-8 p-4 sm:p-8">
      <Suspense fallback={null}>
        <LoginPage />
      </Suspense>
      <ApiStatus />
    </main>
  );
}
