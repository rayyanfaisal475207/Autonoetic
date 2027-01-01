"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import Link from "next/link";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, api, describeError, unwrap } from "@/lib/api";
import { TERMS_CHANGED, termsKey, useProductTerms, type ProductTerms } from "@/lib/terms";

/** Accept the product terms shown (by version; the server records its own text), then reload
 * every panel. Terms that changed meanwhile (412) are fetched again to be read first. */
export function useAcceptTerms() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (terms: ProductTerms) =>
      unwrap(api().POST("/api/v1/consents", { body: { consent_type: "product", version: terms.version } })),
    onSuccess: () => queryClient.invalidateQueries(),
    onError: (error) => {
      if (error instanceof ApiError && error.status === 412) void queryClient.invalidateQueries({ queryKey: termsKey });
    },
  });
}

/**
 * The banner every signed-in page shows while product-use consent is withdrawn, or was given
 * only to an older version of the terms (wireframe §1c). It links to the full terms instead of
 * accepting from here: consent is given where the text is shown.
 */
export function ConsentBanner({ state = "withdrawn" }: { state?: "withdrawn" | "outdated" }) {
  const outdated = state === "outdated";
  return (
    <div role="status" className="border-b border-state-possible/25 bg-state-possible-soft">
      <p className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center gap-x-1.5 gap-y-1 px-4 py-2 text-sm md:px-6">
        <Lock aria-hidden className="size-4 shrink-0 text-state-possible" />
        <strong className="text-state-possible">
          {outdated ? "The product terms changed." : "You withdrew the product terms."}
        </strong>{" "}
        {outdated
          ? "Your data isn't used, and only account pages work, until you accept the new version."
          : "Your data isn't used, and only account pages work."}{" "}
        <Link href="/settings#consents" className="font-medium text-foreground underline underline-offset-4">
          {outdated ? "Read and accept the new terms" : "Review and accept the terms"}
        </Link>
        <span aria-hidden>·</span>
        <Link href="/settings#data" className="font-medium text-foreground underline underline-offset-4">
          Delete documents, sources or single items
        </Link>
      </p>
    </div>
  );
}

/** The full terms with an accept button (Settings → Consents): after a withdrawal, or when
 * the terms changed since the user accepted them. */
export function AcceptTerms({ outdated = false }: { outdated?: boolean }) {
  const accept = useAcceptTerms();
  const { data: terms, error } = useProductTerms();
  const changed = accept.error instanceof ApiError && accept.error.status === 412;
  return (
    <Alert variant="warning">
      <AlertTitle>{outdated ? "The product terms changed" : "Product terms withdrawn"}</AlertTitle>
      <AlertDescription className="flex flex-col gap-3">
        <p>
          {outdated
            ? "Read the new version. Accepting it lets Autonoetic keep using your sources for the purposes you allow on each one."
            : "Accepting the terms again lets Autonoetic use your sources for the purposes you allow on each one."}
        </p>
        <div
          tabIndex={0}
          role="region"
          aria-label={terms ? `Product terms v${terms.version}` : "Product terms"}
          className="max-h-40 overflow-y-auto whitespace-pre-line rounded-md border p-3 text-foreground"
        >
          {terms?.text ?? (error ? describeError(error) : "Loading the terms…")}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" onClick={() => terms && accept.mutate(terms)} disabled={!terms || accept.isPending}>
            {accept.isPending ? "Accepting…" : terms ? `Accept terms v${terms.version}` : "Accept terms"}
          </Button>
          {accept.isError ? <span role="status">{changed ? TERMS_CHANGED : describeError(accept.error)}</span> : null}
        </div>
      </AlertDescription>
    </Alert>
  );
}
