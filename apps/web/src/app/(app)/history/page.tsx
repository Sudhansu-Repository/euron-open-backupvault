import type { Metadata } from "next";
import { Suspense } from "react";

import { HistoryScreen } from "@/features/runs/components/history-screen";

export const metadata: Metadata = { title: "Backup history" };

export default function Page() {
  return (
    <Suspense>
      <HistoryScreen />
    </Suspense>
  );
}
