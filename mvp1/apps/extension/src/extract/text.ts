/**
 * Readable text limits (plan module M21). Pure.
 *
 * The backend accepts at most 100 KB of UTF-8 (`MAX_READABLE_TEXT_BYTES`). Longer text is cut at a
 * character boundary and marked `truncated`; the content version is the hash of what is sent.
 */
import { contentVersionId, normalizeReadableText } from '../core/identity/content-version';

export const MAX_READABLE_TEXT_BYTES = 100 * 1024;

export function truncateUtf8(text: string, maxBytes: number): { text: string; truncated: boolean } {
  const bytes = new TextEncoder().encode(text);
  if (bytes.length <= maxBytes) return { text, truncated: false };
  let end = maxBytes;
  // Step back to the start of a UTF-8 character (continuation bytes are 10xxxxxx).
  while (end > 0 && (bytes[end]! & 0xc0) === 0x80) end -= 1;
  return { text: new TextDecoder().decode(bytes.subarray(0, end)).trimEnd(), truncated: true };
}

export interface PreparedText {
  text: string;
  truncated: boolean;
  contentVersionId: string;
}

/** Normalize, cap and hash. Null when nothing readable is left. */
export async function prepareText(raw: string, maxBytes = MAX_READABLE_TEXT_BYTES): Promise<PreparedText | null> {
  const normalized = normalizeReadableText(raw);
  if (!normalized) return null;
  const { text, truncated } = truncateUtf8(normalized, Math.min(maxBytes, MAX_READABLE_TEXT_BYTES));
  if (!text) return null;
  return { text, truncated, contentVersionId: await contentVersionId(text) };
}

/** A BCP 47-like language tag the contract accepts, or null. */
export function languageTag(lang: string | null | undefined): string | null {
  const tag = lang?.trim();
  return tag && /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(tag) ? tag : null;
}
