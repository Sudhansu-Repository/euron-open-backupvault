import type { Metadata } from "next";
import { Suspense } from "react";

import { TeamScreen } from "@/features/settings/components/team-screen";

export const metadata: Metadata = { title: "Team" };

export default function Page() {
  return (
    <Suspense>
      <TeamScreen />
    </Suspense>
  );
}
