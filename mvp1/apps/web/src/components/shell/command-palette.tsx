"use client";

import { CornerDownLeft, MessageSquare, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useMemo, useState, type KeyboardEvent } from "react";

import { NAV_ICONS } from "@/components/shell/nav-icons";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { GROUP_LABELS, type NavItem } from "@/lib/sections";
import { cn } from "@/lib/utils";

interface Option {
  id: string;
  label: string;
  hint: string;
  href: string;
  ask?: boolean;
}

/** Chat with the question in its composer, ready to send (nothing is sent from here). */
export function askHref(question: string): string {
  return `/chat?q=${encodeURIComponent(question.trim())}`;
}

/**
 * The command palette (plan §6), opened with Ctrl K or ⌘K or the search button: jump to any page,
 * or type a question and press Enter to open Chat with it. A combobox over a listbox, so the
 * arrow keys move and Enter chooses; Escape closes and focus returns to where it was.
 */
export function CommandPalette({
  open,
  onOpenChange,
  items,
  returnFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: readonly NavItem[];
  /** Where focus goes back to on close: what had it when the palette opened. */
  returnFocus?: () => HTMLElement | null;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();

  const options = useMemo<Option[]>(() => {
    const q = query.trim().toLowerCase();
    const pages: Option[] = [{ href: "/", label: "Home", group: "ask" as const }, ...items]
      .filter((i) => !q || i.label.toLowerCase().includes(q))
      .map((i) => ({
        id: `page-${i.href}`,
        label: i.label,
        hint: i.href === "/" ? "Page" : GROUP_LABELS[i.group],
        href: i.href,
      }));
    const ask: Option[] = q ? [{ id: "ask", label: `Ask: “${query.trim()}”`, hint: "Open Chat with this question", href: askHref(query), ask: true }] : [];
    return [...ask, ...pages];
  }, [items, query]);

  const choose = (option: Option | undefined) => {
    if (!option) return;
    onOpenChange(false);
    setQuery("");
    router.push(option.href);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((a) => Math.min(a + 1, options.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(options[active]);
    }
  };

  const activeOption = options[Math.min(active, options.length - 1)];

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) setQuery("");
      }}
    >
      <DialogContent
        closeLabel="Close search"
        className="top-[12vh] max-w-xl translate-y-0 gap-0 overflow-hidden p-0"
        onCloseAutoFocus={(event) => {
          const target = returnFocus?.();
          if (target && target.isConnected) {
            event.preventDefault();
            target.focus();
          }
        }}
      >
        <DialogTitle className="sr-only">Search or ask</DialogTitle>
        <DialogDescription className="sr-only">
          Type to find a page, or type a question and press Enter to open Chat with it.
        </DialogDescription>
        <div className="flex items-center gap-3 border-b px-4">
          <Search aria-hidden className="size-4 shrink-0 text-muted-foreground" />
          <input
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={activeOption ? `${listId}-${activeOption.id}` : undefined}
            aria-autocomplete="list"
            aria-label="Search pages or ask a question"
            autoFocus
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            onKeyDown={onKeyDown}
            placeholder="Search pages or ask a question…"
            className="h-14 flex-1 bg-transparent pr-8 text-[0.9375rem] outline-none placeholder:text-muted-foreground focus-visible:outline-none"
          />
        </div>
        <ul id={listId} role="listbox" aria-label="Results" className="max-h-[50vh] overflow-y-auto p-2">
          {options.map((option, index) => {
            const Icon = option.ask ? MessageSquare : (NAV_ICONS[option.href] ?? Search);
            const selected = index === active;
            return (
              <li
                key={option.id}
                id={`${listId}-${option.id}`}
                role="option"
                aria-selected={selected}
                onMouseMove={() => setActive(index)}
                onClick={() => choose(option)}
                className={cn(
                  "flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-sm",
                  selected ? "bg-primary-soft text-primary-soft-foreground" : "text-foreground",
                )}
              >
                <Icon aria-hidden className={cn("size-4 shrink-0", selected ? "text-primary" : "text-muted-foreground")} />
                <span className="flex-1 truncate">{option.label}</span>
                <span className={cn("text-caption", selected ? "text-primary-soft-foreground" : "text-muted-foreground")}>{option.hint}</span>
                {selected ? <CornerDownLeft aria-hidden className="size-3.5" /> : null}
              </li>
            );
          })}
          {options.length === 0 ? <li className="px-3 py-6 text-center text-sm text-muted-foreground">No page matches.</li> : null}
        </ul>
        <div className="flex items-center gap-3 border-t bg-surface-sunken px-4 py-2 text-caption text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <Kbd>↑</Kbd>
            <Kbd>↓</Kbd> to move
          </span>
          <span className="inline-flex items-center gap-1">
            <Kbd>Enter</Kbd> to open
          </span>
          <span className="inline-flex items-center gap-1">
            <Kbd>Esc</Kbd> to close
          </span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
