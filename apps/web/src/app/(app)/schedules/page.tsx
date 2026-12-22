import type { Metadata } from "next";
import { Suspense } from "react";

import { SchedulesScreen } from "@/features/jobs/components/schedules-screen";

export const metadata: Metadata = { title: "Schedules" };

export default function Page() {
  return (
    <Suspense>
      <SchedulesScreen />
    </Suspense>
  );
}
