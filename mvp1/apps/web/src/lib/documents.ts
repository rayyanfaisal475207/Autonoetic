import type { DocumentVersion } from "@/lib/api";

export const TERMINAL = new Set(["parsed", "partial", "failed", "too_large"]);

export type StatusView = { text: string; tone: "good" | "warning" | "bad" | "neutral"; busy: boolean };

/** What a version's processing state means to the user (wireframe §2). */
export function statusView(version: Pick<DocumentVersion, "parse_status" | "error_code" | "searchable">): StatusView {
  switch (version.parse_status) {
    case "queued":
      return { text: "Queued", tone: "neutral", busy: true };
    case "parsing":
      return { text: "Reading", tone: "neutral", busy: true };
    case "parsed":
      return version.searchable
        ? { text: "Ready", tone: "good", busy: false }
        : { text: "No text found: scanned files need OCR (MVP 4)", tone: "warning", busy: false };
    case "partial":
      return { text: "Partly readable: some pages have no text", tone: "warning", busy: false };
    case "too_large":
      return { text: "Too large to read", tone: "bad", busy: false };
    case "failed":
      return { text: "Couldn't read this file", tone: "bad", busy: false };
    default:
      return { text: version.parse_status, tone: "neutral", busy: !TERMINAL.has(version.parse_status) };
  }
}

export function formatBytes(bytes: number | null | undefined): string | null {
  if (bytes == null) return null;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** The document ID inside a 409 duplicate_upload detail ("already uploaded as document <id>"). */
export function duplicateOf(detail: string | null | undefined): string | null {
  const match = detail?.match(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i);
  return match ? match[0] : null;
}
