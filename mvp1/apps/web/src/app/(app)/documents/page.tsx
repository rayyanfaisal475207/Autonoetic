import type { Metadata } from "next";

import { SectionPlaceholder } from "@/components/section-placeholder";
import { sectionFor } from "@/lib/sections";

export const metadata: Metadata = { title: "Documents" };

export default function DocumentsPage() {
  return <SectionPlaceholder section={sectionFor("/documents")} />;
}
