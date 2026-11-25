import type { Metadata } from "next";

import { SectionPlaceholder } from "@/components/section-placeholder";
import { sectionFor } from "@/lib/sections";

export const metadata: Metadata = { title: "Chat" };

export default function ChatPage() {
  return <SectionPlaceholder section={sectionFor("/chat")} />;
}
