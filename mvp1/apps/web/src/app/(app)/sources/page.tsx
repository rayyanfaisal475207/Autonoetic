import type { Metadata } from "next";

import { SectionPlaceholder } from "@/components/section-placeholder";
import { sectionFor } from "@/lib/sections";

export const metadata: Metadata = { title: "Sources" };

export default function SourcesPage() {
  return <SectionPlaceholder section={sectionFor("/sources")} />;
}
