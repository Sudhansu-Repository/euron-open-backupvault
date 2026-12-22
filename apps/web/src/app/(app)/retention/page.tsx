import type { Metadata } from "next";
import { Suspense } from "react";

import { RetentionScreen } from "@/features/policies/components/retention-screen";

export const metadata: Metadata = { title: "Retention" };

export default function Page() {
  return (
    <Suspense>
      <RetentionScreen />
    </Suspense>
  );
}
