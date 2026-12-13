import type { Metadata } from "next";

import { BriefsList } from "@/components/briefs/briefs-list";

export const metadata: Metadata = { title: "Briefs" };

export default function BriefsPage() {
  return <BriefsList />;
}
