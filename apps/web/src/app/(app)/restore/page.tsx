import type { Metadata } from "next";
import { Suspense } from "react";

import { RestoreScreen } from "@/features/restores/components/restore-screen";

export const metadata: Metadata = { title: "Restore Center" };

export default function Page() {
  return (
    <Suspense>
      <RestoreScreen />
    </Suspense>
  );
}
