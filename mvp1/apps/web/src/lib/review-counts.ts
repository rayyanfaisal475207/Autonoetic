import { useQuery } from "@tanstack/react-query";

import { queryKeys } from "@/lib/api";
import { fetchCommitments } from "@/lib/commitments";
import { fetchConflicts } from "@/lib/conflicts";
import { fetchReview } from "@/lib/people";

/**
 * What waits for the user's review, from the existing endpoints and with the same query keys as
 * their pages, so a decision on a page updates the counts (redesign plan §6). A count the API
 * didn't give stays undefined and is simply not shown.
 */
export function useReviewCounts(): { conflicts?: number; identity?: number; ownerUnclear?: number } {
  const conflicts = useQuery({ queryKey: queryKeys.conflicts, queryFn: fetchConflicts });
  const identity = useQuery({ queryKey: queryKeys.identityReview, queryFn: fetchReview });
  const unclear = useQuery({
    queryKey: queryKeys.commitmentList("owner_unclear", "open"),
    queryFn: () => fetchCommitments("owner_unclear", "open"),
  });
  return {
    conflicts: conflicts.data?.open_count,
    identity: identity.data?.length,
    ownerUnclear: unclear.data?.length,
  };
}
