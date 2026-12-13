"use client";

import { useQuery } from "@tanstack/react-query";

import { BriefView } from "@/components/briefs/brief-view";
import { fetchMe, queryKeys } from "@/lib/api";

/** The brief in the user's time zone. */
export function BriefPage({ briefId }: { briefId: string }) {
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  return <BriefView briefId={briefId} timeZone={me.data?.timezone ?? undefined} />;
}
