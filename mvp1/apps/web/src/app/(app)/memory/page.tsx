import type { Metadata } from "next";

import { SectionPlaceholder } from "@/components/section-placeholder";
import { sectionFor } from "@/lib/sections";

export const metadata: Metadata = { title: "Memory" };

export default function MemoryPage() {
  return <SectionPlaceholder section={sectionFor("/memory")} />;
}
