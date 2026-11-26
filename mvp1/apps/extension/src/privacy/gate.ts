/**
 * The privacy gate in the pipeline (plan module M12): observer -> normalize -> decide -> next.
 *
 * Private pages stop here: nothing about them (URL, title or hash) is stored, counted by URL or
 * passed on. Decisions are made fresh for every event from the current rules and consent, so a
 * rule change or a pause applies at once, without a restart (extension spec §22).
 *
 * The class of a page always comes from its raw URL (see normalize.ts).
 */
import { decide, type Decision, type PrivacyInputs } from '../core/privacy/engine';
import { normalizeUrl, type NormalizedPage } from '../core/normalize';
import type { ConsentService } from '../consent/service';
import type { Candidate, Sink } from '../observe/observer';
import { getRules } from './rules-store';

export interface GatedCandidate {
  candidate: Candidate;
  /** Present for URL-bearing candidates that were not private. */
  page?: Extract<NormalizedPage, { supported: true }>;
  decision?: Decision;
}

export type GatedSink = (gated: GatedCandidate) => Promise<void> | void;

export const dropGated: GatedSink = () => undefined;

export class PrivacyGate {
  private readonly counts: Record<string, number> = {};

  constructor(
    private readonly consent: ConsentService,
    private readonly next: GatedSink = dropGated,
  ) {}

  async inputs(): Promise<PrivacyInputs> {
    const [consent, rules] = await Promise.all([this.consent.get(), getRules()]);
    return {
      paused: consent.state === 'paused',
      rules: rules.rules,
      ruleVersion: rules.ruleVersion,
      defaultMode: rules.defaultMode ?? consent.startingMode ?? 'metadata_only',
      starterCategories: consent.starterCategories,
      starterExemptions: rules.starterExemptions,
    };
  }

  async decideUrl(rawUrl: string): Promise<{ page: NormalizedPage; decision: Decision }> {
    const page = normalizeUrl(rawUrl);
    return { page, decision: decide(page, await this.inputs()) };
  }

  private count(key: string): void {
    this.counts[key] = (this.counts[key] ?? 0) + 1;
  }

  /** Observer sink. */
  readonly sink: Sink = async (candidate) => {
    if (candidate.url === undefined) {
      // Activation, removal, focus and idle carry no URL: engagement (M17) needs them.
      await this.next({ candidate });
      return;
    }
    const { page, decision } = await this.decideUrl(candidate.url);
    this.count(`${decision.level}:${decision.reason}`);
    if (decision.level === 'private' || !page.supported) return; // INV-2: nothing kept
    await this.next({ candidate, page, decision });
  };

  /** Counts by level and reason only; never a URL. */
  stats(): Record<string, number> {
    return { ...this.counts };
  }
}
