/**
 * Selective readable-text extraction (plan module M21; INV-3, INV-4, INV-5).
 *
 * For a session whose page is eligible (eligibility.ts) and still open in a tab, the bundled
 * extractor is injected into that tab's main frame. Its text is normalized, capped at 100 KB and
 * hashed; unchanged content (same version as already sent for the page) and deleted content
 * (tombstoned) are never sent again. A content event is queued to follow its metadata event:
 * the transport sends it only once the metadata event has been accepted.
 *
 * Metadata-only pages never reach the injector. Failures leave the session `failed` (visible)
 * and keep its metadata.
 */
import { EXT_CONTRACT_VERSION, type ContentEvent } from '../contract';
import type { Clock } from '../core/clock';
import { contentDecision } from '../core/identity/content-version';
import { uuidv7 } from '../core/identity/event-id';
import { normalizeUrl } from '../core/normalize';
import { bandsFrom, type Bands } from '../core/scoring/bands';
import { SESSION_WINDOW_MS } from '../core/sessions/visit-session';
import { isTombstoned } from '../dedupe/tombstones';
import { tabLinks } from '../measure/sessions';
import { getDb, updateActivity, type ActivityRecord } from '../storage';
import { enqueue } from '../transport';
import { extractionEligibility, type Eligibility, type Ineligible } from './eligibility';
import { languageTag, MAX_READABLE_TEXT_BYTES, prepareText } from './text';

/** Readability's version, as the contract's `extraction_method`. */
export const EXTRACTION_METHOD = 'readability@0.6.0';

export interface PageDecisionNow {
  level: 'private' | 'metadata_only' | 'full';
  supported: boolean;
  capped: boolean;
}

export interface ExtractorDeps {
  clock: Clock;
  /** Collection enabled (not paused, not off). */
  collecting: () => Promise<boolean>;
  /** The privacy decision for a URL now (rules, pause and starter list included). */
  decide: (url: string) => Promise<PageDecisionNow>;
  /** Host access granted for the page's origin (the optional permission). */
  hasOriginAccess: (url: string) => Promise<boolean>;
  /** The tab's current URL, or undefined if the tab is gone. */
  tabUrl: (tabId: number) => Promise<string | undefined>;
  /** Run the bundled extractor in the tab's main frame and return its result. */
  inject: (tabId: number) => Promise<unknown>;
  config: () => Promise<{ bands?: Partial<Bands>; maxTextBytes?: number } | null>;
  installId: () => Promise<string>;
  /** Refresh the session's metadata event (it now carries the content version). */
  recommit: (record: ActivityRecord) => Promise<unknown>;
  newEventId?: (at: number) => string;
  log?: (message: string, error?: unknown) => void;
}

export type ExtractionOutcome = 'queued' | 'unchanged' | 'failed' | 'no_tab' | 'tab_moved' | 'no_event' | Ineligible;

interface ExtractorResult {
  ok: boolean;
  text?: unknown;
  lang?: unknown;
  error?: unknown;
}

const isResult = (value: unknown): value is ExtractorResult => typeof value === 'object' && value !== null && typeof (value as ExtractorResult).ok === 'boolean';

export class ContentExtractor {
  private readonly newEventId: (at: number) => string;
  private chain: Promise<unknown> = Promise.resolve();

  constructor(private readonly deps: ExtractorDeps) {
    this.newEventId = deps.newEventId ?? ((at) => uuidv7(at, crypto.getRandomValues(new Uint8Array(10))));
  }

  /** Consider one session. One extraction at a time. */
  consider(record: ActivityRecord): Promise<ExtractionOutcome> {
    const run = this.chain.then(() => this.considerNow(record));
    this.chain = run.catch(() => undefined);
    return run;
  }

  /** Consider every session that is open in a tab now (run with each flush). */
  async considerOpenTabs(): Promise<ExtractionOutcome[]> {
    const db = await getDb();
    const outcomes: ExtractionOutcome[] = [];
    for (const link of Object.values(await tabLinks())) {
      const record = await db.get('activity', [link.urlId, link.visitSessionId]);
      if (record) outcomes.push(await this.consider(record));
    }
    return outcomes;
  }

  async eligibility(record: ActivityRecord): Promise<Eligibility> {
    const url = record.normalized_url;
    const [collecting, decision, access, tombstoned, config] = await Promise.all([
      this.deps.collecting(),
      url ? this.deps.decide(url) : Promise.resolve<PageDecisionNow>({ level: 'private', supported: false, capped: false }),
      url ? this.deps.hasOriginAccess(url) : Promise.resolve(false),
      isTombstoned([record.url_id], this.deps.clock),
      this.deps.config(),
    ]);
    return extractionEligibility({
      collecting,
      privacyLevel: decision.level === 'full' && record.privacy_level === 'full' ? 'full' : decision.level === 'private' ? 'private' : 'metadata_only',
      hostPermission: access,
      normalPage: decision.supported && !decision.capped,
      tombstoned,
      suppressed: record.suppressed || record.deletion_state !== 'active',
      score: record.importance?.score ?? null,
      saved: record.saved === true,
      bands: bandsFrom(config?.bands),
      processingState: record.processing_state,
    });
  }

  private async considerNow(passed: ActivityRecord): Promise<ExtractionOutcome> {
    const db = await getDb();
    const key: [string, string] = [passed.url_id, passed.visit_session_id];
    const record = (await db.get('activity', key)) ?? passed;
    if (!record.event_id) return 'no_event';
    const eligibility = await this.eligibility(record);
    if (!eligibility.eligible) return eligibility.reason;

    const tabId = Object.entries(await tabLinks()).find(([, l]) => l.urlId === record.url_id && l.visitSessionId === record.visit_session_id)?.[0];
    if (tabId === undefined) return 'no_tab';
    if (!(await this.stillShows(Number(tabId), record))) return 'tab_moved';

    let result: unknown;
    try {
      result = await this.deps.inject(Number(tabId));
    } catch (error) {
      this.deps.log?.('extraction failed', error);
      return this.fail(key);
    }
    // The tab may have navigated while the extractor ran: never keep text from another page.
    if (!(await this.stillShows(Number(tabId), record))) return 'tab_moved';
    if (!isResult(result) || !result.ok || typeof result.text !== 'string') return this.fail(key);

    const config = await this.deps.config();
    const prepared = await prepareText(result.text, config?.maxTextBytes ?? MAX_READABLE_TEXT_BYTES);
    if (!prepared) return this.fail(key);

    // Privacy may have changed while extracting: check again, with the text in hand.
    if (!(await this.eligibility(record)).eligible) return 'not_full';

    const previous = await this.previousVersion(record);
    const tombstoned = await isTombstoned([prepared.contentVersionId], this.deps.clock);
    const decision = contentDecision(previous, prepared.contentVersionId, tombstoned);
    if (decision !== 'send') {
      // Already sent (unchanged) or deleted (tombstoned): nothing new leaves the device.
      const updated = await updateActivity(key, (current) => ({
        ...current,
        processing_state: 'processed',
        content_version_id: decision === 'unchanged' ? prepared.contentVersionId : null,
      }));
      if (updated) await this.deps.recommit(updated);
      return 'unchanged';
    }

    const now = this.deps.clock.now();
    const event: ContentEvent = {
      event_id: this.newEventId(now),
      event_version: EXT_CONTRACT_VERSION,
      install_id: await this.deps.installId(),
      metadata_event_id: record.event_id,
      observed_at: new Date(now).toISOString(),
      privacy_level: 'full',
      url_id: record.url_id,
      content_version_id: prepared.contentVersionId,
      readable_text: prepared.text,
      truncated: prepared.truncated,
      extraction_method: EXTRACTION_METHOD,
      language: languageTag(typeof result.lang === 'string' ? result.lang : null),
    };
    await enqueue(
      {
        kind: 'content',
        eventId: event.event_id,
        payload: event,
        privacyLevel: 'full',
        urlId: record.url_id,
        pageUrl: record.normalized_url,
        // Not before its metadata event (the transport also waits for that one to be accepted).
        notBefore: record.first_observed_at + SESSION_WINDOW_MS,
      },
      this.deps.clock,
    );
    const updated = await updateActivity(key, (current) => ({
      ...current,
      processing_state: 'queued',
      content_version_id: prepared.contentVersionId,
    }));
    if (updated) await this.deps.recommit(updated);
    return 'queued';
  }

  private async stillShows(tabId: number, record: ActivityRecord): Promise<boolean> {
    const url = await this.deps.tabUrl(tabId).catch(() => undefined);
    if (!url) return false;
    const page = normalizeUrl(url);
    return page.supported && page.normalizedUrl === record.normalized_url;
  }

  /** The content version already sent (or queued) for this page, in any session. */
  private async previousVersion(record: ActivityRecord): Promise<string | null> {
    const sessions = await (await getDb()).getAllFromIndex('activity', 'by_url', record.url_id);
    const done = sessions
      .filter((s) => s.content_version_id && (s.processing_state === 'queued' || s.processing_state === 'processed'))
      .sort((a, b) => b.first_observed_at - a.first_observed_at);
    return done[0]?.content_version_id ?? null;
  }

  private async fail(key: [string, string]): Promise<'failed'> {
    await updateActivity(key, (current) => ({ ...current, processing_state: 'failed' }));
    return 'failed';
  }
}
