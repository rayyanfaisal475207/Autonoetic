import type { Metadata } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Autonoetic", template: "%s · Autonoetic" },
  description: "Evidence-backed personal memory: answers with citations from your own sources.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Rendered per request, so Next.js can put the CSP nonce from src/proxy.ts on its scripts.
  await connection();
  return (
    <html lang="en">
      <body className="min-h-dvh">
        <a
          href="#content"
          className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:ring-2 focus:ring-ring"
        >
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
