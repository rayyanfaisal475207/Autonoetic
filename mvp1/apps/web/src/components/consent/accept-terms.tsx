"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import Link from "next/link";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { api, describeError, unwrap } from "@/lib/api";
import { PRODUCT_TERMS } from "@/lib/terms";

/** Grant product-use consent again with the exact terms text, then reload every panel. */
export function useAcceptTerms() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api().POST("/api/v1/consents", {
          body: {
            consent_type: "product",
            version: PRODUCT_TERMS.version,
            consent_text: PRODUCT_TERMS.text,
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries(),
  });
}

/**
 * The banner every signed-in page shows while product-use consent is withdrawn (wireframe
 * §1c). It links to the full terms instead of accepting from here: consent is given where
 * the text is shown.
 */
export function ConsentBanner() {
  return (
    <div role="status" className="border-b border-state-possible/25 bg-state-possible-soft">
      <p className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center gap-x-1.5 gap-y-1 px-4 py-2 text-sm md:px-6">
        <Lock aria-hidden className="size-4 shrink-0 text-state-possible" />
        <strong className="text-state-possible">You withdrew the product terms.</strong> Your data isn&apos;t used, and only account
        pages work.{" "}
        <Link href="/settings#consents" className="font-medium text-foreground underline underline-offset-4">
          Review and accept the terms
        </Link>
      </p>
    </div>
  );
}

/** The full terms with an accept button (Settings → Consents). */
export function AcceptTerms() {
  const accept = useAcceptTerms();
  return (
    <Alert variant="warning">
      <AlertTitle>Product terms withdrawn</AlertTitle>
      <AlertDescription className="flex flex-col gap-3">
        <p>
          Accepting the terms again lets Autonoetic use your sources for the purposes you allow on
          each one.
        </p>
        <div
          tabIndex={0}
          role="region"
          aria-label={`Product terms v${PRODUCT_TERMS.version}`}
          className="max-h-40 overflow-y-auto whitespace-pre-line rounded-md border p-3 text-foreground"
        >
          {PRODUCT_TERMS.text}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" onClick={() => accept.mutate()} disabled={accept.isPending}>
            {accept.isPending ? "Accepting…" : `Accept terms v${PRODUCT_TERMS.version}`}
          </Button>
          {accept.isError ? <span role="status">{describeError(accept.error)}</span> : null}
        </div>
      </AlertDescription>
    </Alert>
  );
}
