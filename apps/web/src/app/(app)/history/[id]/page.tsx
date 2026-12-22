import type { Metadata } from "next";
import { Suspense } from "react";

import { RunDetailScreen } from "@/features/runs/components/run-detail-screen";

export const metadata: Metadata = { title: "Backup run" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense>
      <RunDetailScreen id={id} />
    </Suspense>
  );
}
