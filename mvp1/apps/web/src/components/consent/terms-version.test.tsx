import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ConsentsPanel } from "@/components/settings/consents-panel";
import { type Consent, productConsentState } from "@/lib/api";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery } from "@/test/render";
import { TERMS, TERMS_ROUTE } from "@/test/terms";

import { ConsentBanner } from "./accept-terms";

/** The product terms are versioned (REQ-4.1-01): a consent to an older version no longer counts. */

const OLDER = "0.9";

function product(version: string, extra: Partial<Consent> = {}): Consent {
  return { id: `c-${version}`, consent_type: "product", version, granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null, ...extra };
}

describe("productConsentState", () => {
  it("is current only while an active consent is for the current version", () => {
    expect(productConsentState([product(TERMS.version)], TERMS.version)).toBe("current");
    expect(productConsentState([product(OLDER), product(TERMS.version)], TERMS.version)).toBe("current");
    expect(productConsentState([product(OLDER)], TERMS.version)).toBe("outdated");
  });

  it("is withdrawn when no product consent is active, whatever its version", () => {
    expect(productConsentState([], TERMS.version)).toBe("withdrawn");
    expect(productConsentState([product(TERMS.version, { withdrawn_at: "2026-11-25T10:00:00Z" })], TERMS.version)).toBe("withdrawn");
    expect(productConsentState([{ ...product(TERMS.version), consent_type: "research_reporting" }], TERMS.version)).toBe("withdrawn");
  });

  it("counts any active consent while the current version isn't known yet", () => {
    expect(productConsentState([product(OLDER)])).toBe("current");
  });
});

describe("ConsentBanner", () => {
  it("says the terms changed, not that they were withdrawn", () => {
    render(<ConsentBanner state="outdated" />);
    expect(screen.getByRole("status")).toHaveTextContent("The product terms changed.");
    expect(screen.queryByText("You withdrew the product terms.")).toBeNull();
    expect(screen.getByRole("link", { name: "Read and accept the new terms" })).toHaveAttribute("href", "/settings#consents");
  });

  it("says the terms were withdrawn after a withdrawal", () => {
    render(<ConsentBanner />);
    expect(screen.getByRole("status")).toHaveTextContent("You withdrew the product terms.");
  });
});

describe("ConsentsPanel after the terms changed", () => {
  it("shows the older acceptance as older and asks for the new version", async () => {
    let consents: Consent[] = [product(OLDER)];
    const calls = mockApi({
      ...TERMS_ROUTE,
      "GET /api/v1/consents": () => ({ status: 200, body: consents }),
      "GET /api/v1/sources": { status: 403, body: { status: 403, code: "consent_required" } },
      "POST /api/v1/consents": () => {
        const granted = product(TERMS.version, { granted_at: "2026-11-25T11:00:00Z" });
        consents = [...consents, granted];
        return { status: 201, body: granted };
      },
    });
    const { container } = renderWithQuery(<ConsentsPanel />);
    expect(await screen.findByText("The product terms changed")).toBeInTheDocument();
    expect(await screen.findByText("Older version")).toBeInTheDocument();
    expect(screen.getByText(new RegExp(`^Version ${OLDER}`))).toBeInTheDocument();
    await expectAccessible(container);

    await userEvent.click(screen.getByRole("button", { name: `Accept terms v${TERMS.version}` }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST" && c.path === "/api/v1/consents")?.body).toEqual({
        consent_type: "product",
        version: TERMS.version,
      }),
    );
    await waitFor(() => expect(screen.queryByText("The product terms changed")).toBeNull());
    expect(screen.getByText("Older version")).toBeInTheDocument(); // the old row stays on record
  });
});
