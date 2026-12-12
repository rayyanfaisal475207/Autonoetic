import type { Metadata } from "next";

import { IdentityReview } from "@/components/people/identity-review";

export const metadata: Metadata = { title: "Review possible duplicates" };

export default function IdentityReviewPage() {
  return <IdentityReview />;
}
