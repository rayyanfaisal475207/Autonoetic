"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Menu, Search } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { ConsentBanner } from "@/components/consent/accept-terms";
import { AccountMenu } from "@/components/shell/account-menu";
import { Breadcrumb, crumbsFor } from "@/components/shell/breadcrumb";
import { DemoRibbon } from "@/components/shell/demo-ribbon";
import { ModelBanner } from "@/components/shell/model-banner";
import { Sidebar, type NavCount } from "@/components/shell/sidebar";
import { Kbd } from "@/components/ui/kbd";
import { api, fetchConsents, type Me, productConsentState, queryKeys, unwrap } from "@/lib/api";
import { badgeLabel, useUnreadCount } from "@/lib/notifications";
import { useReviewCounts } from "@/lib/review-counts";
import { currentHref, EVALUATION_SECTION, navItems, SECTIONS } from "@/lib/sections";
import { useProductTerms } from "@/lib/terms";
import { cn } from "@/lib/utils";

// Loaded only when first opened (plan §8.6: no large client bundles up front).
const CommandPalette = dynamic(() => import("@/components/shell/command-palette").then((m) => m.CommandPalette), {
  ssr: false,
});

const COLLAPSED_KEY = "autonoetic-sidebar-collapsed";

function count(value: number | undefined, text: (n: number) => string): NavCount | undefined {
  return value ? { value, text: text(value) } : undefined;
}

/**
 * The signed-in frame (redesign plan §6): a grouped left sidebar and a slim top bar with the
 * breadcrumb, search or ask (Ctrl K), the insights bell and the account menu. Kept exactly: the
 * skip link first, <main id="content">, nav "Main" with aria-current, and sign-out clearing
 * the query cache.
 */
export function AppShell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  // The phone menu is open on the page it was opened on; navigating closes it.
  const [menuOpenAt, setMenuOpenAt] = useState<string | null>(null);
  const menuOpen = menuOpenAt === pathname;
  // The shell renders only in the browser (after /me answers), so storage can be read here.
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem(COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteLoaded, setPaletteLoaded] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const focusBeforePalette = useRef<HTMLElement | null>(null);

  const evaluator = (me.roles ?? []).includes("evaluator");
  const items = useMemo(() => navItems(evaluator ? [...SECTIONS, EVALUATION_SECTION] : SECTIONS), [evaluator]);
  const current = pathname === "/" ? "/" : currentHref(pathname, items);
  const consents = useQuery({ queryKey: queryKeys.consents, queryFn: fetchConsents });
  const terms = useProductTerms();
  const consentState = consents.isSuccess ? productConsentState(consents.data, terms.data?.version) : "current";
  const unread = useUnreadCount();
  const review = useReviewCounts();
  const counts: Record<string, NavCount | undefined> = {
    "/conflicts": count(review.conflicts, (n) => `${n} open`),
    "/people/review": count(review.identity, (n) => `${n} waiting`),
    "/commitments": count(review.ownerUnclear, (n) => `${n} with an unclear owner`),
    "/insights": count(unread, (n) => `${n} unread`),
  };
  const signOut = useMutation({
    mutationFn: () => unwrap(api().POST("/api/v1/auth/logout")),
    onSettled: () => {
      queryClient.clear(); // no other user's data may survive a sign-out in this tab
      router.replace("/sign-in");
    },
  });

  const openPalette = useCallback(() => {
    focusBeforePalette.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setPaletteLoaded(true);
    setPaletteOpen(true);
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openPalette();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [openPalette]);

  const closeMenu = useCallback(() => setMenuOpenAt(null), []);
  const toggleCollapsed = useCallback(() => {
    setCollapsed((was) => {
      try {
        window.localStorage.setItem(COLLAPSED_KEY, was ? "0" : "1");
      } catch {
        // storage blocked: this page only
      }
      return !was;
    });
  }, []);

  return (
    <div className="relative min-h-dvh">
      {/* The sidebar's surface for the whole page height (the sidebar itself is fixed). */}
      <div
        aria-hidden
        className={cn("absolute inset-y-0 left-0 hidden border-r bg-surface-sunken md:block", collapsed ? "w-16" : "w-64")}
      />
      <Sidebar
        items={items}
        current={current}
        counts={counts}
        open={menuOpen}
        collapsed={collapsed}
        synthetic={me.data_class === "synthetic"}
        onClose={closeMenu}
        onToggleCollapsed={toggleCollapsed}
        menuButton={menuButton}
      />
      <div className={cn("flex min-h-dvh flex-col transition-[padding] duration-250 ease-soft", collapsed ? "md:pl-16" : "md:pl-64")}>
        <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur-md supports-[backdrop-filter]:bg-background/70">
          <div className="flex h-14 items-center gap-3 px-4 md:px-6">
            <button
              ref={menuButton}
              type="button"
              className="inline-flex size-9 items-center justify-center rounded-md hover:bg-accent md:hidden"
              aria-expanded={menuOpen}
              aria-controls="main-nav"
              onClick={() => setMenuOpenAt(menuOpen ? null : pathname)}
            >
              <Menu aria-hidden className="size-5" />
              <span className="sr-only">Menu</span>
            </button>
            <Breadcrumb crumbs={crumbsFor(pathname, items, current)} />
            <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
              <button
                type="button"
                onClick={openPalette}
                aria-keyshortcuts="Control+K Meta+K"
                className="inline-flex h-9 items-center gap-2 rounded-md border border-input bg-card px-2.5 text-sm text-muted-foreground shadow-xs transition-colors hover:border-primary/40 hover:text-foreground sm:w-60 lg:w-72"
              >
                <Search aria-hidden className="size-4" />
                <span className="sr-only sm:not-sr-only sm:flex-1 sm:text-left">Search or ask</span>
                <Kbd className="hidden sm:inline-flex">Ctrl K</Kbd>
              </button>
              <Link
                href="/insights"
                aria-label={badgeLabel(unread)}
                className="relative inline-flex size-9 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
              >
                <Bell aria-hidden className="size-[1.125rem]" />
                {unread ? (
                  <span
                    aria-hidden
                    data-testid="unread-badge"
                    className="absolute right-0.5 top-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold text-primary-foreground ring-2 ring-background tabular"
                  >
                    {unread > 99 ? "99+" : unread}
                  </span>
                ) : null}
              </Link>
              <AccountMenu me={me} onSignOut={() => signOut.mutate()} signingOut={signOut.isPending} />
            </div>
          </div>
        </header>
        {me.demo_world ? <DemoRibbon world={me.demo_world} /> : null}
        {consentState === "current" ? null : <ConsentBanner state={consentState} />}
        <ModelBanner />
        <main id="content" className="mx-auto w-full max-w-[1200px] flex-1 px-4 py-6 md:px-6 md:py-8">
          {children}
        </main>
      </div>
      {paletteLoaded ? <CommandPalette
          open={paletteOpen}
          onOpenChange={setPaletteOpen}
          items={items}
          returnFocus={() => focusBeforePalette.current}
        /> : null}
    </div>
  );
}
