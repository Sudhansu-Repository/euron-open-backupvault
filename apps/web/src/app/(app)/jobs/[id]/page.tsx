import type { Metadata } from "next";
import { Suspense } from "react";

import { JobDetailScreen } from "@/features/jobs/components/job-detail-screen";

export const metadata: Metadata = { title: "Backup job" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense>
      <JobDetailScreen id={id} />
    </Suspense>
  );
}
