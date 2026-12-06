import { Suspense } from "react";
import { AuthGate } from "@/lib/auth";
import { Shell } from "@/components/shell";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense>
      <AuthGate>
        <Shell>
          <Suspense>{children}</Suspense>
        </Shell>
      </AuthGate>
    </Suspense>
  );
}
