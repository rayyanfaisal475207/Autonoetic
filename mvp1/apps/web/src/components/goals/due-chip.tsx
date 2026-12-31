import { CalendarClock } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { dueTone, formatDue } from "@/lib/goals";

/**
 * The due chip (wireframe §18c): "due 15 Mar", amber within two days, red once past. Overdue is
 * said in words, never by colour alone, and never changes a status (REQ-4.13-13).
 */
export function DueChip({ due, overdue = false, now }: { due: string | null | undefined; overdue?: boolean; now?: number }) {
  if (!due) return null;
  const tone = dueTone(due, overdue, now);
  return (
    <Badge tone={tone === "neutral" ? "neutral" : tone}>
      <CalendarClock aria-hidden />
      {overdue ? `Overdue: was due ${formatDue(due)}` : `due ${formatDue(due)}`}
    </Badge>
  );
}
