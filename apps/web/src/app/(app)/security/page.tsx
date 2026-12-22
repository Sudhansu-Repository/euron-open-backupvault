import type { Metadata } from "next";
import { Suspense } from "react";

import { SecurityScreen } from "@/features/keys/components/security-screen";

export const metadata: Metadata = { title: "Encryption" };

export default function Page() {
  return (
    <Suspense>
      <SecurityScreen />
    </Suspense>
  );
}
