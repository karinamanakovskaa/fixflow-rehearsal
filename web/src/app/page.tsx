import { ApiStatus } from "@/components/ApiStatus";

export default function HomePage() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6 p-8">
      <h1 className="text-3xl font-semibold tracking-tight">FixFlow</h1>
      <ApiStatus />
    </main>
  );
}
