/**
 * Visit sessions (plan module M16; extension spec §8 "Visit count", "Revisit behavior", §24;
 * decision D14). Pure: time and IDs come in as arguments.
 *
 * - A visit session for a page (url_id) starts at its first counted visit and lasts a fixed
 *   30 minutes. A refresh, back/forward or duplicate event inside the window counts nothing.
 * - Inside the window, a new counted visit happens only on new information: the readable content
 *   changed (full-processing pages, content_version_id) or, when no content is known, a known title
 *   changed (a page's title first becoming known as it loads is not a change).
 * - A counted visit in a later session for the same page is a revisit.
 * - Every counted visit's time is kept, so recency can be computed once, in the score (M20).
 */
import { MINUTE } from '../clock';

export const SESSION_WINDOW_MS = 30 * MINUTE;

export interface SessionState {
  visitSessionId: string;
  /** First counted visit of this session. */
  startedAt: number;
  visitCount: number;
  /** Times of the counted visits in this session. */
  visitTimes: number[];
  title: string | null;
  contentVersionId: string | null;
  isRevisit: boolean;
}

export interface VisitInput {
  at: number;
  title: string | null;
  contentVersionId: string | null;
}

export interface VisitOutcome {
  state: SessionState;
  /** True when this observation counted as a visit. */
  counted: boolean;
  /** True when it opened a new session (and so a new record). */
  newSession: boolean;
}

/**
 * Apply one observation of a page. `previous` is the page's latest session, if any;
 * `newSessionId` is used only when a new session starts.
 */
export function recordVisit(previous: SessionState | undefined, input: VisitInput, newSessionId: () => string): VisitOutcome {
  if (!previous || input.at >= previous.startedAt + SESSION_WINDOW_MS) {
    return {
      state: {
        visitSessionId: newSessionId(),
        startedAt: input.at,
        visitCount: 1,
        visitTimes: [input.at],
        title: input.title,
        contentVersionId: input.contentVersionId,
        isRevisit: previous !== undefined,
      },
      counted: true,
      newSession: true,
    };
  }
  if (input.at < previous.startedAt) {
    // An event older than the session (out-of-order delivery): never counted, never rewinds time.
    return { state: previous, counted: false, newSession: false };
  }
  const contentChanged =
    input.contentVersionId !== null && previous.contentVersionId !== null && input.contentVersionId !== previous.contentVersionId;
  const titleChanged =
    input.contentVersionId === null &&
    previous.contentVersionId === null &&
    previous.title !== null && // the first real title of a load is not new information
    input.title !== null &&
    input.title !== previous.title;
  const state: SessionState = {
    ...previous,
    title: input.title ?? previous.title,
    contentVersionId: input.contentVersionId ?? previous.contentVersionId,
  };
  if (!contentChanged && !titleChanged) return { state, counted: false, newSession: false };
  return {
    state: { ...state, visitCount: previous.visitCount + 1, visitTimes: [...previous.visitTimes, input.at] },
    counted: true,
    newSession: false,
  };
}

/**
 * The title worth keeping: null when empty or when it is only the browser's placeholder (the URL,
 * with or without its scheme, shown until the page sets a title).
 */
export function meaningfulTitle(title: string | undefined | null, rawUrl: string): string | null {
  const t = title?.trim();
  if (!t) return null;
  const withoutScheme = rawUrl.replace(/^[a-z][a-z0-9+.-]*:\/\//i, '');
  if (t === rawUrl || t === withoutScheme || t === withoutScheme.replace(/\/$/, '')) return null;
  return t;
}
