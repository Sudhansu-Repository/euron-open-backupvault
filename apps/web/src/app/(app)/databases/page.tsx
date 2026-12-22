import type { Metadata } from "next";
import { Suspense } from "react";

import { DatabasesScreen } from "@/features/resources/components/databases-screen";

export const metadata: Metadata = { title: "Databases" };

export default function Page() {
  return (
    <Suspense>
      <DatabasesScreen />
    </Suspense>
  );
}
