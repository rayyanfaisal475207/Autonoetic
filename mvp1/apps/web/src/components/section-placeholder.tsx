import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Section } from "@/lib/sections";

/** A section whose screens arrive with a later epic: says which one and where it's designed. */
export function SectionPlaceholder({ section }: { section: Section }) {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold tracking-tight">{section.label}</h1>
      <Card>
        <CardHeader>
          <CardTitle>Coming with {section.epic}</CardTitle>
          <CardDescription>{section.summary}</CardDescription>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          <p>
            Designed in the MVP 1 wireframes, {section.wireframe}.{" "}
            {section.backend === "ready"
              ? "The API for this screen is already available."
              : "The API for this screen is still being built."}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
