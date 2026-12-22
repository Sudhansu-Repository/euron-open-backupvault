import type { Metadata } from "next";
import { Suspense } from "react";

import { DestinationsScreen } from "@/features/destinations/components/destinations-screen";

export const metadata: Metadata = { title: "Destinations" };

export default function Page() {
  return (
    <Suspense>
      <DestinationsScreen />
    </Suspense>
  );
}
