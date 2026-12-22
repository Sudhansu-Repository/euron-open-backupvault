import type { Metadata } from "next";
import { Suspense } from "react";

import { FilesScreen } from "@/features/resources/components/files-screen";

export const metadata: Metadata = { title: "File sources" };

export default function Page() {
  return (
    <Suspense>
      <FilesScreen />
    </Suspense>
  );
}
