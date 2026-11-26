/**
 * Importance of one page session (plan module M20): relevance (M19) plus visits, engagement and
 * feedback, with weights and bands from central config.
 *
 * - Never computed for private pages, while paused, or for suppressed (ignored) pages.
 * - V counts every counted visit of the page in the last 30 days, across its sessions.
 * - The result `{score, components, weights_version}` goes on the session's event and is kept on
 *   the activity record; `explain` turns it into words for the review screens.
 */
import type { Config, ScoringContext } from '../contract';
import { DAY, type Clock } from '../core/clock';
import { bandsFrom, type Bands } from '../core/scoring/bands';
import { explain, type Explanation } from '../core/scoring/explain';
import type { Relevance } from '../core/scoring/relevance';
import {
  engagementComponent,
  feedbackComponent,
  scoreFrom,
  SPEC_WEIGHTS_VERSION,
  visitComponent,
  VISIT_WINDOW_DAYS,
  weightsFrom,
  type Components,
  type Weights,
} from '../core/scoring/score';
import { getDb, type ActivityRecord } from '../storage';
import { relevanceForPage } from './relevance';

export interface Importance {
  score: number;
  components: Components;
  weights_version: string;
}

export interface ImportanceDeps {
  clock: Clock;
  context: () => Promise<ScoringContext | null>;
  config: () => Promise<Config | null>;
  paused: () => Promise<boolean>;
}

export interface Scored {
  importance: Importance;
  relevance: Relevance;
  weights: Weights;
  bands: Bands;
  visitsLast30Days: number;
}

export class ImportanceScorer {
  constructor(private readonly deps: ImportanceDeps) {}

  /** Null when the page must not be scored (paused, suppressed, deleted). */
  async score(record: ActivityRecord): Promise<Scored | null> {
    if (record.suppressed || record.deletion_state !== 'active') return null;
    const [context, config, paused] = await Promise.all([this.deps.context(), this.deps.config(), this.deps.paused()]);
    // Readable text joins the title once extraction exists (M21), for full pages only.
    const relevance = await relevanceForPage(record, context, { paused });
    if (!relevance) return null;
    const now = this.deps.clock.now();
    // The page's other sessions from storage, plus this one as passed in (it may be newer).
    const stored = await (await getDb()).getAllFromIndex('activity', 'by_url', record.url_id);
    const sessions = [...stored.filter((s) => s.visit_session_id !== record.visit_session_id), record];
    const visitTimes = sessions.filter((s) => s.deletion_state === 'active').flatMap((s) => s.visit_times);
    const components: Components = {
      G: relevance.G.score,
      P: relevance.P.score,
      I: relevance.I.score,
      V: visitComponent(visitTimes, now),
      E: engagementComponent(record.engagement_active_s),
      F: feedbackComponent(record.saved === true),
    };
    const weights = weightsFrom(config?.weights);
    const score = scoreFrom(components, weights, { emptyContext: relevance.emptyContext });
    return {
      importance: { score, components, weights_version: config?.weights_version ?? SPEC_WEIGHTS_VERSION },
      relevance,
      weights,
      bands: bandsFrom(config?.bands),
      visitsLast30Days: visitTimes.filter((t) => t <= now && now - t <= VISIT_WINDOW_DAYS * DAY).length,
    };
  }

  async explain(record: ActivityRecord): Promise<Explanation | null> {
    const scored = await this.score(record);
    if (!scored) return null;
    return explain({
      score: scored.importance.score,
      components: scored.importance.components,
      weights: scored.weights,
      bands: scored.bands,
      relevance: scored.relevance,
      visitsLast30Days: scored.visitsLast30Days,
      activeSeconds: record.engagement_active_s,
      saved: record.saved === true,
    });
  }
}
