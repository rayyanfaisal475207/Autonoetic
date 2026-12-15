"use client";

import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, type RefObject } from "react";

import { Logo, LogoMark } from "@/components/brand/logo";
import { NAV_ICONS } from "@/components/shell/nav-icons";
import { GROUP_LABELS, type NavItem, type SectionGroup } from "@/lib/sections";
import { cn } from "@/lib/utils";

const TOP_GROUPS: SectionGroup[] = ["ask", "know", "review", "prepare", "sources"];

export interface NavCount {
  value: number;
  /** Read to screen readers next to the link, e.g. "2 open". */
  text: string;
}

function NavLink({
  item,
  current,
  count,
  collapsed,
  onNavigate,
}: {
  item: { href: string; label: string };
  current: boolean;
  count?: NavCount;
  collapsed: boolean;
  onNavigate: () => void;
}) {
  const Icon = NAV_ICONS[item.href];
  const countId = `nav-count-${item.href.replace(/\W+/g, "-")}`;
  return (
    <li className="relative">
      <Link
        href={item.href}
        aria-current={current ? "page" : undefined}
        aria-describedby={count ? countId : undefined}
        title={collapsed ? item.label : undefined}
        onClick={onNavigate}
        className={cn(
          "group/nav flex h-9 items-center gap-3 rounded-md px-2.5 text-sm transition-colors duration-150",
          current
            ? "bg-primary-soft font-medium text-primary-soft-foreground"
            : "text-muted-foreground hover:bg-accent hover:text-foreground",
          collapsed && "md:justify-center md:px-0",
        )}
      >
        {Icon ? (
          <Icon
            aria-hidden
            strokeWidth={1.75}
            className={cn("size-[1.125rem] shrink-0", current ? "text-primary" : "text-muted-foreground group-hover/nav:text-foreground")}
          />
        ) : null}
        <span className={cn("truncate", collapsed && "md:sr-only")}>{item.label}</span>
        {count && count.value > 0 ? (
          <span
            aria-hidden
            className={cn(
              "ml-auto inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 text-[0.6875rem] font-semibold tabular",
              current ? "bg-card text-primary" : "bg-primary-soft text-primary-soft-foreground",
              collapsed && "md:absolute md:right-1 md:top-0.5 md:h-4 md:min-w-4 md:px-1 md:text-[0.625rem]",
            )}
          >
            {count.value > 99 ? "99+" : count.value}
          </span>
        ) : null}
      </Link>
      {count && count.value > 0 ? (
        <span id={countId} className="sr-only">
          {count.text}
        </span>
      ) : null}
    </li>
  );
}

/**
 * The left sidebar (plan §6): groups Home · Ask · Know · Review · Prepare · Sources, with
 * Settings at the bottom. Below md it is the off-canvas menu the top bar's button opens
 * (aria-controls="main-nav"); closed, it is hidden from the keyboard and screen readers.
 */
export function Sidebar({
  items,
  current,
  counts,
  open,
  collapsed,
  synthetic,
  onClose,
  onToggleCollapsed,
  menuButton,
}: {
  items: NavItem[];
  current: string | null;
  counts: Record<string, NavCount | undefined>;
  open: boolean;
  collapsed: boolean;
  synthetic: boolean;
  onClose: () => void;
  onToggleCollapsed: () => void;
  menuButton: RefObject<HTMLButtonElement | null>;
}) {
  const nav = useRef<HTMLElement>(null);

  // Opened on a phone: focus moves into the menu; Escape closes it and returns to the button.
  useEffect(() => {
    if (!open) return;
    nav.current?.querySelector<HTMLElement>("a[href]")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
        menuButton.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, menuButton]);

  const reviewTotal = items
    .filter((i) => i.group === "review" && i.href !== "/insights")
    .reduce((sum, i) => sum + (counts[i.href]?.value ?? 0), 0);

  return (
    <>
      {open ? (
        <div aria-hidden className="fixed inset-0 z-40 bg-[oklch(0.21_0.025_265/40%)] backdrop-blur-[2px] animate-fade-in md:hidden" onClick={onClose} />
      ) : null}
      <aside
        aria-label="Sidebar"
        data-open={open}
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r bg-surface-sunken transition-[transform,visibility,width] duration-250 ease-soft md:z-30 md:translate-x-0",
          collapsed ? "md:w-16" : "md:w-64",
          open ? "translate-x-0 shadow-lg" : "max-md:invisible max-md:-translate-x-full",
        )}
      >
        <div className={cn("flex h-14 shrink-0 items-center px-4", collapsed && "md:justify-center md:px-0")}>
          {collapsed ? (
            <>
              <LogoMark className="hidden text-primary md:block" title="Autonoetic" />
              <Logo className="md:hidden" />
            </>
          ) : (
            <Logo />
          )}
        </div>
        <nav id="main-nav" ref={nav} aria-label="Main" className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 pb-3">
          <ul className="flex flex-col gap-0.5">
            <NavLink item={{ href: "/", label: "Home" }} current={current === "/"} collapsed={collapsed} onNavigate={onClose} />
          </ul>
          {TOP_GROUPS.map((group) => {
            const inGroup = items.filter((i) => i.group === group);
            if (inGroup.length === 0) return null;
            const headingId = `nav-group-${group}`;
            return (
              <div key={group} className="mt-4">
                <p
                  id={headingId}
                  className={cn(
                    "mb-1 flex items-center px-2.5 text-[0.6875rem] font-semibold uppercase tracking-[0.08em] text-muted-foreground",
                    collapsed && "md:sr-only",
                  )}
                >
                  {GROUP_LABELS[group]}
                  {group === "review" && reviewTotal > 0 ? (
                    <span aria-hidden className="ml-auto font-medium normal-case tracking-normal tabular">
                      {reviewTotal}
                    </span>
                  ) : null}
                </p>
                {collapsed ? <div aria-hidden className="mx-3 mb-1 hidden h-px bg-border md:block" /> : null}
                <ul aria-labelledby={headingId} className="flex flex-col gap-0.5">
                  {inGroup.map((item) => (
                    <NavLink
                      key={item.href}
                      item={item}
                      current={current === item.href}
                      count={counts[item.href]}
                      collapsed={collapsed}
                      onNavigate={onClose}
                    />
                  ))}
                </ul>
              </div>
            );
          })}
          <ul className="mt-auto flex flex-col gap-0.5 border-t pt-3">
            {items
              .filter((i) => i.group === "account")
              .map((item) => (
                <NavLink key={item.href} item={item} current={current === item.href} collapsed={collapsed} onNavigate={onClose} />
              ))}
          </ul>
        </nav>
        <div className={cn("flex shrink-0 items-center gap-2 border-t px-3 py-3", collapsed && "md:flex-col md:px-2")}>
          {synthetic ? (
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border bg-card px-2.5 py-1 text-caption font-medium text-muted-foreground",
                collapsed && "md:sr-only",
              )}
            >
              <span aria-hidden className="size-1.5 rounded-full bg-evidence" />
              Synthetic account
            </span>
          ) : null}
          <button
            type="button"
            onClick={onToggleCollapsed}
            aria-label={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}
            title={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}
            className="ml-auto hidden size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground md:inline-flex"
          >
            {collapsed ? <PanelLeftOpen aria-hidden className="size-4" /> : <PanelLeftClose aria-hidden className="size-4" />}
          </button>
        </div>
      </aside>
    </>
  );
}
