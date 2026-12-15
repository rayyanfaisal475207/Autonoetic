"use client";

import { Monitor, Moon, Sun, type LucideIcon } from "lucide-react";
import { useId, useSyncExternalStore } from "react";

import { readTheme, serverTheme, setTheme, subscribeTheme, type ThemeChoice } from "@/lib/theme";
import { cn } from "@/lib/utils";

const CHOICES: { value: ThemeChoice; label: string; hint: string; icon: LucideIcon }[] = [
  { value: "light", label: "Light", hint: "Always light", icon: Sun },
  { value: "dark", label: "Dark", hint: "Always dark", icon: Moon },
  { value: "system", label: "System", hint: "Follow your system setting", icon: Monitor },
];

/** Light, dark or follow the system (plan §4.4, §7.13). Stored in this browser only; the same
 * choice as in the account menu. */
export function AppearancePanel() {
  const name = useId();
  const theme = useSyncExternalStore(subscribeTheme, readTheme, serverTheme);
  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="sr-only">Theme</legend>
      <div className="grid gap-3 sm:grid-cols-3">
        {CHOICES.map((c) => (
          <label
            key={c.value}
            className={cn(
              "flex cursor-pointer items-start gap-3 rounded-lg border bg-card p-4 transition-colors hover:border-primary/40",
              "has-[:checked]:border-primary has-[:checked]:bg-primary-soft has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
            )}
          >
            <input
              type="radio"
              name={name}
              value={c.value}
              checked={theme === c.value}
              onChange={() => setTheme(c.value)}
              className="mt-0.5 size-4 focus-visible:outline-none"
            />
            <span className="flex flex-col gap-0.5">
              <span className="flex items-center gap-1.5 text-sm font-medium text-foreground">
                <c.icon aria-hidden className="size-4" />
                {c.label}
              </span>
              <span className="text-caption text-muted-foreground">{c.hint}</span>
            </span>
          </label>
        ))}
      </div>
      <p className="text-small text-muted-foreground">Kept in this browser only. Nothing is sent to the server.</p>
    </fieldset>
  );
}
