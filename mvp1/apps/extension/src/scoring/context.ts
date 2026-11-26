/**
 * Scoring context (plan module M19; decisions D12, D13).
 *
 * GET /ext/v1/scoring-context gives each goal, project and interest as a label plus keywords:
 * the minimum the extension needs to compute relevance locally. It is fetched after sign-in,
 * every 6 hours and when the config version changes, with `If-None-Match`, so an unchanged
 * context (304) is not downloaded again. It is cached in chrome.storage.local and removed on
 * sign-out, since it describes the user.
 */
import type { AuthService } from '../auth';
import { validators, type ScoringContext } from '../contract';
import type { Clock } from '../core/clock';
import { local } from '../storage';

export const SCORING_CONTEXT_PERIOD_MINUTES = 6 * 60;
export const SCORING_CONTEXT_ALARM = 'scoring-context' as const;

export type RefreshOutcome = 'updated' | 'unchanged' | 'skipped';

export interface ScoringContextDeps {
  auth: Pick<AuthService, 'authorized' | 'status'>;
  clock: Clock;
}

export class ScoringContextService {
  private running: Promise<RefreshOutcome> | undefined;

  constructor(private readonly deps: ScoringContextDeps) {}

  /** The cached context, or null before the first successful fetch. */
  async get(): Promise<ScoringContext | null> {
    return (await local.get('scoringContext'))?.value ?? null;
  }

  /** Fetch if changed. Single-flight: concurrent callers share one request. */
  refresh(): Promise<RefreshOutcome> {
    this.running ??= this.fetch().finally(() => {
      this.running = undefined;
    });
    return this.running;
  }

  private async fetch(): Promise<RefreshOutcome> {
    if (!(await this.deps.auth.status()).signedIn) return 'skipped';
    const cached = await local.get('scoringContext');
    const response = await this.deps.auth.authorized({
      method: 'GET',
      path: '/ext/v1/scoring-context',
      validate: validators.validateScoringContext,
      ...(cached?.etag ? { headers: { 'if-none-match': cached.etag } } : {}),
    });
    const now = this.deps.clock.now();
    if (response.status === 304 && cached) {
      await local.set('scoringContext', { ...cached, fetchedAt: now });
      return 'unchanged';
    }
    const value = response.data as ScoringContext;
    await local.set('scoringContext', {
      etag: response.headers.get('etag'),
      contextVersion: value.context_version,
      value,
      fetchedAt: now,
    });
    return 'updated';
  }

  async clear(): Promise<void> {
    await local.remove('scoringContext');
  }
}
