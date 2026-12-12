import type { Metadata } from "next";

import { PersonDetail } from "@/components/people/person-detail";

export const metadata: Metadata = { title: "Person" };

export default async function PersonPage({ params }: { params: Promise<{ entityId: string }> }) {
  const { entityId } = await params;
  return <PersonDetail entityId={entityId} />;
}
