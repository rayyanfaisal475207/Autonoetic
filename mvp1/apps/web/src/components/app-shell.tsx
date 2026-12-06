"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Menu } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { ConsentBanner } from "@/components/consent/accept-terms";
import { Button } from "@/components/ui/button";
import { api, fetchConsents, hasActiveProductConsent, type Me, queryKeys, unwrap } from "@/lib/api";
import { badgeLabel, useUnreadCount } from "@/lib/notifications";
import { EVALUATION_SECTION, SECTIONS } from "@/lib/sections";
import { cn } from "@/lib/utils";

export function AppShell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [menuOpen, setMenuOpen] = useState(false);
  const sections = (me.roles ?? []).includes("evaluator") ? [...SECTIONS, EVALUATION_SECTION] : SECTIONS;
  const consents = useQuery({ queryKey: queryKeys.consents, queryFn: fetchConsents });
  const withdrawn = consents.isSuccess && !hasActiveProductConsent(consents.data);
  const unread = useUnreadCount();
  const signOut = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/auth/logout")),
    onSettled: () => {
      queryClient.clear(); // no other user's data may survive a sign-out in this tab
      router.replace("/sign-in");
    },
  });

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-4 px-4 py-3">
          <Link href="/" className="text-lg font-semibold tracking-tight">
            Autonoetic
          </Link>
          {me.data_class === "synthetic" ? (
            <span className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground">
              Synthetic account
            </span>
          ) : null}
          <div className="ml-auto flex items-center gap-3">
            <Link
              href="/insights"
              aria-label={badgeLabel(unread)}
              className="relative inline-flex size-8 items-center justify-center rounded-md hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Bell aria-hidden className="size-4" />
              {unread ? (
                <span
                  aria-hidden
                  data-testid="unread-badge"
                  className="absolute -top-0.5 -right-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold text-primary-foreground"
                >
                  {unread > 99 ? "99+" : unread}
                </span>
              ) : null}
            </Link>
            <span className="hidden text-sm text-muted-foreground sm:inline">{me.display_name}</span>
            <Button variant="outline" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
              Sign out
            </Button>
            <Button
              variant="ghost"
              size="sm"
              className="md:hidden"
              aria-expanded={menuOpen}
              aria-controls="main-nav"
              onClick={() => setMenuOpen((open) => !open)}
            >
              <Menu aria-hidden className="size-4" />
              <span className="sr-only">Menu</span>
            </Button>
          </div>
        </div>
        <nav
          id="main-nav"
          aria-label="Main"
          className={cn("mx-auto w-full max-w-6xl px-4 pb-2 md:block", menuOpen ? "block" : "hidden")}
        >
          <ul className="flex flex-col gap-1 md:flex-row md:gap-2">
            {sections.map((section) => {
              const current = pathname === section.href || pathname.startsWith(`${section.href}/`);
              return (
                <li key={section.href}>
                  <Link
                    href={section.href}
                    aria-current={current ? "page" : undefined}
                    onClick={() => setMenuOpen(false)}
                    className={cn(
                      "block rounded-md px-3 py-1.5 text-sm hover:bg-accent",
                      current ? "bg-accent font-medium" : "text-muted-foreground",
                    )}
                  >
                    {section.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </header>
      {me.demo_world ? (
        <div role="note" aria-label="Demo data" className="border-b bg-muted">
          <p className="mx-auto w-full max-w-6xl px-4 py-2 text-sm">
            <span className="font-semibold">Demo data</span> · loaded from the synthetic world{" "}
            {me.demo_world.toUpperCase()}. Nothing here is real, and an operator can reset it.
          </p>
        </div>
      ) : null}
      {withdrawn ? <ConsentBanner /> : null}
      <main id="content" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        {children}
      </main>
    </div>
  );
}
