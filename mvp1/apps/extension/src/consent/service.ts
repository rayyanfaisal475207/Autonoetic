/**
 * Consent and collection state (plan module M08; extension spec §5, §17; decisions D02, D17).
 *
 * - Collection stays off until the user signs in, reviews what may and may never be collected,
 *   picks a starting mode and presses Enable. The Enable time is the consent epoch: nothing
 *   observed before it may ever be sent, and every event carries it.
 * - "Metadata only" is the preselected mode. "Full processing" needs the optional host
 *   permission; if it is not actually granted, the mode falls back to metadata-only (fail safe).
 * - Re-enabling after a stop goes through review again and gets a new, later epoch, so the
 *   stopped period is never back-filled.
 * - Signing out (for any reason) turns collection off.
 */
import type { Clock } from '../core/clock';
import { INITIAL, isCollecting, transition, type ConsentEvent, type StartingMode } from '../core/consent/machine';
import { STARTER_CATEGORIES, type StarterCategory } from '../core/privacy/starter-list';
import { local, type ConsentRecord } from '../storage';

/** Version of the consent text shown in onboarding. Change it when the text changes. */
export const CONSENT_VERSION = 'ext-consent-1';

export const FULL_ACCESS_ORIGINS = ['https://*/*', 'http://*/*'];

export interface ConsentView extends ConsentRecord {
  collecting: boolean;
  starterCategories: StarterCategory[];
}

export interface ConsentDeps {
  clock: Clock;
  /** True if the optional host permission for full processing is granted. */
  hasFullAccess: () => Promise<boolean>;
  onChange?: (view: ConsentView) => void;
}

function view(record: ConsentRecord): ConsentView {
  return {
    ...record,
    collecting: isCollecting(record.state),
    starterCategories: record.starterCategories ?? [...STARTER_CATEGORIES],
  };
}

export class ConsentService {
  constructor(private readonly deps: ConsentDeps) {}

  async get(): Promise<ConsentView> {
    return view((await local.get('consent')) ?? { ...INITIAL });
  }

  private async save(record: ConsentRecord): Promise<ConsentView> {
    await local.set('consent', record);
    const result = view(record);
    this.deps.onChange?.(result);
    return result;
  }

  /** Apply a state-machine event other than enable. Throws InvalidTransition if not allowed. */
  async apply(event: Exclude<ConsentEvent, { type: 'enable' }>): Promise<ConsentView> {
    const current = (await local.get('consent')) ?? { ...INITIAL };
    const next = transition(current, event);
    return this.save({ ...current, ...next, state: next.state });
  }

  /** Apply `signed_in` if the state allows it; otherwise leave the state as it is. */
  async signedIn(): Promise<ConsentView> {
    const current = await this.get();
    if (current.state === 'installed_off' || current.state === 'stopped') return this.apply({ type: 'signed_in' });
    return current;
  }

  /** Change which starter private-list categories are in force (settings page). */
  async setStarterCategories(categories: readonly StarterCategory[]): Promise<ConsentView> {
    const current = (await local.get('consent')) ?? { ...INITIAL };
    return this.save({
      ...current,
      starterCategories: [...new Set(categories)].filter((c) => STARTER_CATEGORIES.includes(c)),
    });
  }

  async enable(request: { mode: StartingMode; starterCategories: StarterCategory[] }): Promise<ConsentView> {
    const current = (await local.get('consent')) ?? { ...INITIAL };
    const mode: StartingMode = request.mode === 'full' && (await this.deps.hasFullAccess()) ? 'full' : 'metadata_only';
    const next = transition(current, { type: 'enable', at: this.deps.clock.now(), mode });
    return this.save({
      ...current,
      ...next,
      consentVersion: CONSENT_VERSION,
      starterCategories: [...new Set(request.starterCategories)].filter((c) => STARTER_CATEGORIES.includes(c)),
    });
  }
}
