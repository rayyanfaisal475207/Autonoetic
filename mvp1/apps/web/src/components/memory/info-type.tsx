import { Badge } from "@/components/ui/badge";
import { infoTypeLabel, markerView } from "@/lib/memory";

/** What kind of information this is, in words (REQ-4.10-03); the hint explains it. */
export function InfoTypeBadge({ infoType, className }: { infoType: string | null | undefined; className?: string }) {
  const type = infoTypeLabel(infoType);
  if (!type) return null;
  return (
    <Badge className={className} title={type.hint}>
      {type.label}
    </Badge>
  );
}

/** Uncertainty, conflict and stale markers, each in words, never only a colour. */
export function Markers({ markers }: { markers: readonly string[] }) {
  return (
    <>
      {markers.map((marker) => {
        const view = markerView(marker);
        return (
          <Badge key={marker} tone={view.tone}>
            {view.text}
          </Badge>
        );
      })}
    </>
  );
}
