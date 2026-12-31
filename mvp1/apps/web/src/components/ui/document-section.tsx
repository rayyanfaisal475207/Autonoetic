import type { LucideIcon } from "lucide-react";
import { useId, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * One section of a document-like page (wireframe §18c `DocumentSection`): an icon heading and
 * its content, divided from the section above by a hairline. Drawn like the brief's sections.
 */
export function DocumentSection({
  title,
  icon: Icon,
  children,
  className,
  tone = "default",
}: {
  title: ReactNode;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
  tone?: "default" | "warning";
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={cn("flex flex-col gap-2.5 border-t pt-5 first:border-t-0 first:pt-0", className)}>
      <h2 id={id} className="flex items-center gap-2 text-h3 text-foreground">
        <Icon aria-hidden className={cn("size-4", tone === "warning" ? "text-state-possible" : "text-primary")} />
        {title}
      </h2>
      {children}
    </section>
  );
}
