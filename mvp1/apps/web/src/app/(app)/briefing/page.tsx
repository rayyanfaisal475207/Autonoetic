import type { Metadata } from "next";

import { BriefingView } from "@/components/briefing/briefing-view";

export const metadata: Metadata = { title: "Daily briefing" };

export default function BriefingPage() {
  return <BriefingView />;
}
