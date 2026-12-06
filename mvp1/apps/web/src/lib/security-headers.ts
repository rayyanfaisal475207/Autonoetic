// Security headers for the web app (SRS SEC-07, MVP 1 Phase 4 MC1).
//
// Pages get a per-request nonce-based Content-Security-Policy from src/proxy.ts: Next.js reads
// the nonce from the request's policy and puts it on its own scripts, so no inline script
// without the nonce can run. Inline `style` attributes stay allowed (style-src-attr): UI
// libraries set them, and they cannot run code.

export function contentSecurityPolicy(nonce: string, dev: boolean): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'nonce-${nonce}'`,
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' blob: data:",
    "font-src 'self'",
    `connect-src 'self'${dev ? " ws:" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export function newNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return btoa(String.fromCharCode(...bytes));
}

// Sent on every response, pages and static files alike (next.config.ts, fixed at build time).
export const STATIC_SECURITY_HEADERS: { key: string; value: string }[] = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

export const HSTS = "max-age=31536000; includeSubDomains";

// HSTS outside plain-HTTP local development and tests, read at run time (src/proxy.ts), the
// same rule the API uses for secure cookies.
export function hstsWanted(environment: string | undefined): boolean {
  return !["local", "test", undefined, ""].includes(environment);
}
