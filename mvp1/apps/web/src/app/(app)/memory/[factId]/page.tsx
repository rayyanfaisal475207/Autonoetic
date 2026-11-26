import type { Metadata } from "next";

import { FactDetail } from "@/components/memory/fact-detail";

export const metadata: Metadata = { title: "Fact" };

export default async function FactPage({ params }: { params: Promise<{ factId: string }> }) {
  const { factId } = await params;
  return <FactDetail factId={factId} />;
}
