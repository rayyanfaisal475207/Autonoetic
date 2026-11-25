import type { Metadata } from "next";

import { SectionPlaceholder } from "@/components/section-placeholder";
import { sectionFor } from "@/lib/sections";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return <SectionPlaceholder section={sectionFor("/settings")} />;
}
