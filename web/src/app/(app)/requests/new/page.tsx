import { AuthGate } from "@/features/auth/AuthGate";
import { NewRequestForm } from "@/features/requests/NewRequestForm";

export const metadata = { title: "New request · FixFlow" };

export default function Page() {
  return (
    <AuthGate roles={["CUSTOMER"]}>
      <NewRequestForm />
    </AuthGate>
  );
}
