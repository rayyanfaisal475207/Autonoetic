import { CalendarClock, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { dueTone, formatDue } from "@/lib/due";

/**
 * The due chip (wireframe §18c; plan §7.7), shared by goals, plans and commitments: amber within
 * two days, red once overdue, plain once the item is closed. Overdue is also said in words, never
 * by colour alone, and never changes a status (REQ-4.13-13).
 *
 * Without `children` it reads "due 15 Mar" (or "Overdue: was due 15 Mar"); a screen with its own
 * wording passes it as `children`, and then the chip shows even when there is no date.
 */
export function DueChip({
  due,
  overdue = false,
  open = true,
  now,
  icon: Icon = CalendarClock,
  shape,
  className,
  children,
}: {
  due: string | null | undefined;
  overdue?: boolean;
  open?: boolean;
  now?: number;
  icon?: LucideIcon;
  shape?: "default" | "pill";
  className?: string;
  children?: ReactNode;
}) {
  if (!due && children === undefined) return null;
  return (
    <Badge tone={dueTone(due, overdue, now, open)} shape={shape} className={className}>
      <Icon aria-hidden />
      {children ?? (overdue ? `Overdue: was due ${formatDue(due)}` : `due ${formatDue(due)}`)}
    </Badge>
  );
}
