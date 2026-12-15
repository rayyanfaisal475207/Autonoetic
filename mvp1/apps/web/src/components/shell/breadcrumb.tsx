import { ChevronRight } from "lucide-react";
import Link from "next/link";

import { GROUP_LABELS, type NavItem } from "@/lib/sections";

const DETAIL: Record<string, string> = {
  "/memory": "Fact",
  "/people": "Person",
  "/briefs": "Brief",
};

interface Crumb {
  label: string;
  href?: string;
}

export function crumbsFor(pathname: string, items: readonly NavItem[], current: string | null): Crumb[] {
  if (pathname === "/" || !current) return [{ label: "Home" }];
  const item = items.find((i) => i.href === current);
  if (!item) return [{ label: "Home" }];
  const crumbs: Crumb[] = [];
  const group = GROUP_LABELS[item.group];
  if (item.group !== "account" && group !== item.label) crumbs.push({ label: group });
  if (pathname === item.href) {
    crumbs.push({ label: item.label });
  } else {
    crumbs.push({ label: item.label, href: item.href });
    crumbs.push({ label: DETAIL[item.href] ?? "Details" });
  }
  return crumbs;
}

/** Where you are: group › section › detail. The last crumb is the current page. */
export function Breadcrumb({ crumbs }: { crumbs: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1.5 text-sm">
        {crumbs.map((crumb, index) => {
          const last = index === crumbs.length - 1;
          return (
            <li key={`${crumb.label}-${index}`} className={last ? "flex min-w-0 items-center gap-1.5" : "hidden items-center gap-1.5 sm:flex"}>
              {crumb.href ? (
                <Link href={crumb.href} className="text-muted-foreground hover:text-foreground">
                  {crumb.label}
                </Link>
              ) : (
                <span aria-current={last ? "page" : undefined} className={last ? "truncate font-medium text-foreground" : "text-muted-foreground"}>
                  {crumb.label}
                </span>
              )}
              {last ? null : <ChevronRight aria-hidden className="size-3.5 text-muted-foreground/70" />}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
