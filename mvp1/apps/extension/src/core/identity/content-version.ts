/**
 * Content identity (plan module M18; contract rule "content_version_id is the sha256 of
 * readable_text").
 *
 * Readable text is normalized first, and the normalized text is both what is hashed and what is
 * sent, so the backend's check (`content_hash(readable_text)`, UTF-8) gives the same ID.
 * Whitespace-only changes therefore do not make a new version.
 */

/** Unicode NFC, unified line breaks, collapsed spaces, at most one blank line, trimmed. */
export function normalizeReadableText(text: string): string {
  return text
    .normalize('NFC')
    .replace(/\r\n?/g, '\n')
    .replace(/[^\S\n]+/g, ' ')
    .replace(/ ?\n ?/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/** `sha256:<hex>` of the (already normalized) text, encoded as UTF-8. */
export async function contentVersionId(normalizedText: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(normalizedText));
  return `sha256:${Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')}`;
}

export type ContentDecision = 'send' | 'unchanged' | 'tombstoned';

/**
 * Whether extracted content should become a content event: never for deleted (tombstoned)
 * content, and not again when it is the version already sent for the page.
 */
export function contentDecision(previousVersionId: string | null, nextVersionId: string, tombstoned: boolean): ContentDecision {
  if (tombstoned) return 'tombstoned';
  return previousVersionId === nextVersionId ? 'unchanged' : 'send';
}
