import { NextResponse, type NextRequest } from "next/server";

import { contentSecurityPolicy, HSTS, hstsWanted, newNonce } from "@/lib/security-headers";

// Per-request Content-Security-Policy with a fresh nonce (SRS SEC-07). Next.js reads the
// nonce from the request's policy header and applies it to its own scripts while rendering.
export function proxy(request: NextRequest): NextResponse {
  const nonce = newNonce();
  const policy = contentSecurityPolicy(nonce, process.env.NODE_ENV === "development");
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", policy);
  if (hstsWanted(process.env.AUTONOETIC_ENVIRONMENT)) {
    response.headers.set("Strict-Transport-Security", HSTS);
  }
  return response;
}

export const config = {
  matcher: [
    {
      // Pages only: /api is the API's (it sends its own headers), static files need none.
      source: "/((?!api|_next/static|_next/image|favicon.ico).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
