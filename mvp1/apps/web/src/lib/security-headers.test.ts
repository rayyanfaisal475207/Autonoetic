import { describe, expect, it } from "vitest";

import { contentSecurityPolicy, hstsWanted, newNonce, STATIC_SECURITY_HEADERS } from "./security-headers";

describe("security headers (SEC-07)", () => {
  it("allows only same-origin and nonce scripts, and no framing", () => {
    const policy = contentSecurityPolicy("abc", false);
    expect(policy).toContain("script-src 'self' 'nonce-abc' 'strict-dynamic'");
    expect(policy).toContain("frame-ancestors 'none'");
    expect(policy).toContain("object-src 'none'");
    expect(policy).not.toContain("unsafe-eval");
    expect(policy).not.toMatch(/script-src[^;]*unsafe-inline/);
  });

  it("lets the development server evaluate code and reload over a socket", () => {
    const policy = contentSecurityPolicy("abc", true);
    expect(policy).toContain("'unsafe-eval'");
    expect(policy).toContain("connect-src 'self' https://accounts.google.com/gsi/ ws:");
  });

  it("lets only Google's Drive file picker frame into the page (MVP2 4)", () => {
    const policy = contentSecurityPolicy("abc", false);
    expect(policy).toContain("frame-src 'self' https://docs.google.com https://accounts.google.com/gsi/");
    expect(policy).toContain("connect-src 'self' https://accounts.google.com/gsi/");
    // Google's sign-in styles by URL, and the Picker's one dialog stylesheet by its hash.
    expect(policy).toContain(
      "style-src 'self' 'nonce-abc' https://accounts.google.com/gsi/style 'sha256-O5RJqRuy+/mksltO9mWs9LuNKQs/41ZS8QoMC9SP/Fg='",
    );
    expect(policy).not.toMatch(/style-src [^;]*unsafe-inline/);
  });

  it("makes a fresh nonce every time", () => {
    expect(newNonce()).not.toEqual(newNonce());
    expect(newNonce().length).toBeGreaterThanOrEqual(22);
  });

  it("sends HSTS only outside local and test", () => {
    expect(hstsWanted(undefined)).toBe(false);
    expect(hstsWanted("local")).toBe(false);
    expect(hstsWanted("test")).toBe(false);
    expect(hstsWanted("staging")).toBe(true);
    expect(hstsWanted("pilot")).toBe(true);
  });

  it("refuses framing and sniffing on every response", () => {
    const byName = Object.fromEntries(STATIC_SECURITY_HEADERS.map((h) => [h.key, h.value]));
    expect(byName["X-Frame-Options"]).toBe("DENY");
    expect(byName["X-Content-Type-Options"]).toBe("nosniff");
    // The Drive picker's popups answer through window.opener (lib/drive.ts).
    expect(byName["Cross-Origin-Opener-Policy"]).toBe("same-origin-allow-popups");
    // The Picker's referrer-restricted key needs our origin; other sites never get a path.
    expect(byName["Referrer-Policy"]).toBe("strict-origin-when-cross-origin");
  });
});
