/**
 * The readable-text extractor (plan module M21). Injected on demand with
 * chrome.scripting.executeScript into the main frame of one eligible tab, in the extension's
 * isolated world. There is no content script: nothing runs on a page unless the worker decides
 * the page is eligible.
 *
 * It reads a sanitized clone of the page (no form fields, nothing hidden), runs Readability on
 * it and returns plain text. It never changes the page, never sends anything itself, and treats
 * the text as data: nothing in a page can change what the extension does.
 */
import { Readability } from '@mozilla/readability';
import { sanitizedClone } from '../src/extract/sanitize';

export interface ExtractorResult {
  ok: boolean;
  text?: string;
  title?: string | null;
  lang?: string | null;
  length?: number;
  error?: string;
  /** How long sanitizing and Readability took (ms), for performance checks. */
  durationMs?: number;
}

export default defineUnlistedScript((): ExtractorResult => {
  const started = performance.now();
  try {
    const clone = sanitizedClone(document);
    const article = new Readability(clone, { keepClasses: false }).parse();
    const text = article?.textContent ?? '';
    const durationMs = performance.now() - started;
    if (!text.trim()) return { ok: false, error: 'no_readable_text', durationMs };
    return { ok: true, text, title: article?.title ?? null, lang: article?.lang ?? document.documentElement.lang ?? null, length: text.length, durationMs };
  } catch (error) {
    return { ok: false, error: error instanceof Error ? error.name : 'extraction_failed', durationMs: performance.now() - started };
  }
});
