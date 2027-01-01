import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api";

export interface ProductTerms {
  version: string;
  text: string;
}

export const termsKey = ["terms", "product"] as const;

/**
 * The current product terms, as the server holds them (REQ-4.1-01). The page shows this text
 * and sends only its version: the server records its own text, and refuses a version that is
 * no longer current (412), so the page reloads the terms and asks again.
 */
export function useProductTerms() {
  return useQuery({
    queryKey: termsKey,
    queryFn: async (): Promise<ProductTerms> => unwrap(api().GET("/api/v1/terms/product")),
    staleTime: 5 * 60_000,
  });
}

/** 412 from a registration or an acceptance: the terms changed while the page was open. */
export const TERMS_CHANGED = "The product terms changed while this page was open. Read the new version, then accept it.";
