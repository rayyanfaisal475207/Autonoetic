// Security headers for the web app (SRS SEC-07, MVP 1 Phase 4 MC1).
//
// Pages get a per-request nonce-based Content-Security-Policy from src/proxy.ts: Next.js reads
// the nonce from the request's policy and puts it on its own scripts, so no inline script
// without the nonce can run. Inline `style` attributes stay allowed (style-src-attr): UI
// libraries set them, and they cannot run code.
//
// Google Drive's file picker (MVP2 4) is the one third party: Google's Picker renders in an
// iframe on docs.google.com, and Google Identity Services (accounts.google.com/gsi) gives the
// browser its short-lived drive.file token. Their scripts load from our own nonce-bearing code,
// which 'strict-dynamic' already allows; the origins below are the frames, connections and
// styles Google documents for them
// (https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid,
// https://developers.google.com/workspace/drive/picker/guides/web-picker).
const GOOGLE_PICKER_FRAMES = "https://docs.google.com https://accounts.google.com/gsi/";
const GOOGLE_GSI = "https://accounts.google.com/gsi/";
const GOOGLE_GSI_STYLE = "https://accounts.google.com/gsi/style";
// The Picker library adds one <style> element for its dialog. Blocked, the dialog's frame keeps
// the browser's default 150 px height and the file list is cut off (Drive staging proof,
// 2026-12-13). Allowed by its hash, so 'unsafe-inline' stays out; if Google changes the
// stylesheet, the Picker shrinks again and the browser console prints the new hash for here.
const GOOGLE_PICKER_STYLE = "'sha256-O5RJqRuy+/mksltO9mWs9LuNKQs/41ZS8QoMC9SP/Fg='";

export function contentSecurityPolicy(nonce: string, dev: boolean): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'nonce-${nonce}' ${GOOGLE_GSI_STYLE} ${GOOGLE_PICKER_STYLE}`,
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' blob: data:",
    "font-src 'self'",
    `connect-src 'self' ${GOOGLE_GSI}${dev ? " ws:" : ""}`,
    `frame-src 'self' ${GOOGLE_PICKER_FRAMES}`,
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
  // Not same-origin: Google's Picker frame (docs.google.com) checks its referrer-restricted API
  // key against the embedding page, and same-origin sends it no referrer, so Google answered
  // "The API developer key is invalid" (Drive staging proof, 2026-12-13). Other sites get the
  // origin only, never a path or query.
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  // Not plain same-origin: the Drive file picker's popups (Google sign-in for its token, and the
  // mock Picker stub in development) answer through window.opener, which same-origin severs.
  // Pages that open us still get no handle on this window.
  { key: "Cross-Origin-Opener-Policy", value: "same-origin-allow-popups" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

export const HSTS = "max-age=31536000; includeSubDomains";

// HSTS outside plain-HTTP local development and tests, read at run time (src/proxy.ts), the
// same rule the API uses for secure cookies.
export function hstsWanted(environment: string | undefined): boolean {
  return !["local", "test", undefined, ""].includes(environment);
}
