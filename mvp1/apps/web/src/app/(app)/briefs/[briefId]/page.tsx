import type { Metadata } from "next";

import { BriefPage } from "@/components/briefs/brief-page";

export const metadata: Metadata = { title: "Brief" };

export default async function OneBriefPage({ params }: { params: Promise<{ briefId: string }> }) {
  const { briefId } = await params;
  return <BriefPage briefId={briefId} />;
}
