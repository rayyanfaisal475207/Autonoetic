import type { ReactNode } from "react";

import { BrandPanel } from "@/components/brand/brand-panel";

/** Sign in, register and the Google callback: brand panel on the left, the form on the right. */
export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      <BrandPanel />
      <main id="content" className="flex justify-center px-4 py-8 sm:px-8 lg:items-center lg:py-12">
        <div className="flex w-full max-w-md flex-col gap-6">{children}</div>
      </main>
    </div>
  );
}
