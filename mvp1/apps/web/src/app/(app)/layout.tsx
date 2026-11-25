"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { AppShell } from "@/components/app-shell";
import { PanelError, Pending } from "@/components/panel-state";
import { fetchMe, isUnauthenticated, queryKeys } from "@/lib/api";

/** Signed-in area. Who the user is comes from the API; the browser decides nothing. */
export default function SignedInLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const me = useQuery({ queryKey: queryKeys.me, queryFn: fetchMe });
  const signedOut = me.isError && isUnauthenticated(me.error);

  useEffect(() => {
    if (signedOut) router.replace(`/sign-in?next=${encodeURIComponent(pathname)}`);
  }, [signedOut, router, pathname]);

  if (me.isPending || signedOut) {
    return (
      <main id="content">
        <Pending label="Checking your session" />
      </main>
    );
  }
  if (me.isError) {
    return (
      <main id="content">
        <PanelError error={me.error} onRetry={() => void me.refetch()} title="Autonoetic couldn't load" />
      </main>
    );
  }
  return <AppShell me={me.data}>{children}</AppShell>;
}
