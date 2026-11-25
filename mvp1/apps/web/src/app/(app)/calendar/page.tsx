import type { Metadata } from "next";

import { SectionPlaceholder } from "@/components/section-placeholder";
import { sectionFor } from "@/lib/sections";

export const metadata: Metadata = { title: "Calendar" };

export default function CalendarPage() {
  return <SectionPlaceholder section={sectionFor("/calendar")} />;
}
