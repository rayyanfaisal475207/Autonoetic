import type { NextConfig } from "next";

import { STATIC_SECURITY_HEADERS } from "./src/lib/security-headers";

// The browser only ever talks to this origin: /api is proxied to the API, so the session
// cookie is first-party and the Google OAuth callback can come back through the web app.
const apiOrigin = process.env.AUTONOETIC_API_ORIGIN ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  transpilePackages: ["@autonoetic/api-client"],
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
  // Pages also get a nonce-based Content-Security-Policy and, outside local, HSTS: src/proxy.ts.
  async headers() {
    return [{ source: "/:path*", headers: STATIC_SECURITY_HEADERS }];
  },
};

export default config;
