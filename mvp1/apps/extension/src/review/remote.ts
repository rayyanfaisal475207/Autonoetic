/**
 * Memory and identity review against the backend (plan module M24; decision D04).
 *
 * - Memory: GET /memory?tier=…, with each item's evidence, confidence and correction state;
 *   actions Save, Ignore, Delete and Correct via POST /memory/{id}/actions.
 * - Identity: GET /identity-reviews (possible duplicate people, with sources and context);
 *   Same person / Different people / Not sure via POST /identity-reviews/{id}. "Not sure" never
 *   merges, and the backend does not ask again.
 * - Every action carries a UUIDv7 `request_id`: the same action on the same item within a minute
 *   (a double click) reuses it, so the backend applies it exactly once.
 * - If the backend does not serve these reviews yet (404 or contract_unsupported), the screens
 *   link to the web app's pages instead.
 */
import { ApiProblem } from '../api/http';
import type { AuthService } from '../auth';
import {
  validators,
  type IdentityDecisionType,
  type IdentityReview,
  type IdentityReviewList,
  type MemoryActionType,
  type MemoryItem,
  type MemoryPage,
  type RetentionTier,
} from '../contract';
import { MINUTE, type Clock } from '../core/clock';
import { uuidv7 } from '../core/identity/event-id';

export type Unavailable = { available: false; reason: 'signed_out' | 'not_supported' | 'offline'; fallbackUrl: string };

export interface ReviewDeps {
  auth: Pick<AuthService, 'authorized' | 'status'>;
  clock: Clock;
  webAppOrigin: string;
  newId?: (at: number) => string;
}

const REUSE_MS = MINUTE;

function unsupported(error: unknown): boolean {
  return error instanceof ApiProblem && (error.status === 404 || error.code === 'contract_unsupported' || error.code === 'not_found');
}

export class ReviewClient {
  private readonly newId: (at: number) => string;
  private readonly recent = new Map<string, { requestId: string; at: number }>();

  constructor(private readonly deps: ReviewDeps) {
    this.newId = deps.newId ?? ((at) => uuidv7(at, crypto.getRandomValues(new Uint8Array(10))));
  }

  fallback(page: 'memory' | 'identity'): string {
    return `${this.deps.webAppOrigin}/${page}`;
  }

  private unavailable(page: 'memory' | 'identity', reason: Unavailable['reason']): Unavailable {
    return { available: false, reason, fallbackUrl: this.fallback(page) };
  }

  /** One request ID per (item, action) for a minute: a repeated click is the same request. */
  private requestId(key: string): string {
    const now = this.deps.clock.now();
    const known = this.recent.get(key);
    if (known && now - known.at < REUSE_MS) return known.requestId;
    const requestId = this.newId(now);
    this.recent.set(key, { requestId, at: now });
    return requestId;
  }

  async memory(tier?: RetentionTier): Promise<{ available: true; items: MemoryItem[] } | Unavailable> {
    if (!(await this.deps.auth.status()).signedIn) return this.unavailable('memory', 'signed_out');
    try {
      const query = tier ? `?tier=${tier}` : '';
      const { data } = await this.deps.auth.authorized({ method: 'GET', path: `/ext/v1/memory${query}`, validate: validators.validateMemoryPage });
      return { available: true, items: (data as MemoryPage).items };
    } catch (error) {
      return this.unavailable('memory', unsupported(error) ? 'not_supported' : 'offline');
    }
  }

  /** Apply an action. The list is fetched again afterwards, so the answer body is not needed. */
  async memoryAction(memoryId: string, action: MemoryActionType, correctedLabel?: string): Promise<{ ok: true } | Unavailable> {
    if (!(await this.deps.auth.status()).signedIn) return this.unavailable('memory', 'signed_out');
    const label = correctedLabel?.trim();
    if (action === 'correct' && (!label || label.length > 200)) throw new RangeError('a correction needs a label of 1 to 200 characters');
    const key = `memory:${memoryId}:${action}:${label ?? ''}`;
    const body = { action, request_id: this.requestId(key), ...(action === 'correct' ? { corrected_label: label } : {}) };
    try {
      await this.deps.auth.authorized({ method: 'POST', path: `/ext/v1/memory/${encodeURIComponent(memoryId)}/actions`, body });
      return { ok: true };
    } catch (error) {
      if (unsupported(error)) return this.unavailable('memory', 'not_supported');
      if (error instanceof ApiProblem && !error.retryable) this.recent.delete(key);
      throw error;
    }
  }

  async identityReviews(): Promise<{ available: true; reviews: IdentityReview[] } | Unavailable> {
    if (!(await this.deps.auth.status()).signedIn) return this.unavailable('identity', 'signed_out');
    try {
      const { data } = await this.deps.auth.authorized({ method: 'GET', path: '/ext/v1/identity-reviews', validate: validators.validateIdentityReviewList });
      return { available: true, reviews: (data as IdentityReviewList).reviews };
    } catch (error) {
      return this.unavailable('identity', unsupported(error) ? 'not_supported' : 'offline');
    }
  }

  async identityDecision(reviewId: string, decision: IdentityDecisionType): Promise<{ ok: true } | Unavailable> {
    if (!(await this.deps.auth.status()).signedIn) return this.unavailable('identity', 'signed_out');
    // One decision per review: any repeat within the window, whatever was clicked, is the same request.
    const key = `identity:${reviewId}`;
    const body = { decision, request_id: this.requestId(key) };
    try {
      await this.deps.auth.authorized({ method: 'POST', path: `/ext/v1/identity-reviews/${encodeURIComponent(reviewId)}`, body });
      return { ok: true };
    } catch (error) {
      if (unsupported(error)) return this.unavailable('identity', 'not_supported');
      if (error instanceof ApiProblem && !error.retryable) this.recent.delete(key);
      throw error;
    }
  }
}
