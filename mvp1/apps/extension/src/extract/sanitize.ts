/**
 * Page sanitizing for extraction (plan module M21; INV-5). Runs inside the page, in the
 * extension's isolated world, on a clone: the live page is never changed.
 *
 * Removed before Readability sees anything:
 *   - every form field and anything a user may type into: input, textarea, select, option,
 *     [contenteditable], and password fields however they are marked;
 *   - script, style, noscript, template, iframe, frame, object, embed, canvas, svg;
 *   - hidden content: [hidden], [aria-hidden="true"], and anything the live page renders with
 *     display: none or visibility: hidden (computed on the live page, mapped onto the clone).
 * Typed values therefore never reach the text: they live in form fields, which are gone.
 */

export const REMOVED_SELECTOR = [
  'input',
  'textarea',
  'select',
  'option',
  '[contenteditable]:not([contenteditable="false"])',
  '[type="password"]',
  'script',
  'style',
  'noscript',
  'template',
  'iframe',
  'frame',
  'object',
  'embed',
  'canvas',
  'svg',
  '[hidden]',
  '[aria-hidden="true"]',
].join(',');

function isHidden(element: Element, view: Window | null): boolean {
  if (!view) return false;
  const style = view.getComputedStyle(element);
  return style.display === 'none' || style.visibility === 'hidden';
}

/** A sanitized clone of the document. The original is only read. */
export function sanitizedClone(doc: Document): Document {
  const live = Array.from(doc.querySelectorAll('*'));
  const clone = doc.cloneNode(true) as Document;
  const copies = Array.from(clone.querySelectorAll('*'));
  // Same document order on both sides: element i of the live page is element i of the clone.
  const hidden: Element[] = [];
  if (copies.length === live.length) {
    live.forEach((element, i) => {
      if (element !== doc.documentElement && element !== doc.body && isHidden(element, doc.defaultView)) hidden.push(copies[i]!);
    });
  }
  for (const element of hidden) element.remove();
  for (const element of Array.from(clone.querySelectorAll(REMOVED_SELECTOR))) element.remove();
  return clone;
}
