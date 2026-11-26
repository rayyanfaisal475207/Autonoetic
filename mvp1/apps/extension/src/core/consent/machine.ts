/**
 * Collection state machine (plan module M08; extension spec §5, §17).
 *
 *   installed_off --signed_in--> signed_in --begin_review--> reviewing --enable--> enabled
 *   reviewing --leave_review--> signed_in                      enabled <--pause/resume--> paused
 *   enabled | paused --stop--> stopped --begin_review--> reviewing (re-enable: a new epoch)
 *   any state --signed_out--> installed_off (and after a stop, signing in again -> signed_in)
 *
 * Collection happens only in `enabled`. Every other state collects nothing.
 */

export type CollectionState = 'installed_off' | 'signed_in' | 'reviewing' | 'enabled' | 'paused' | 'stopped';

export type StartingMode = 'metadata_only' | 'full';

export type ConsentEvent =
  | { type: 'signed_in' }
  | { type: 'signed_out' }
  | { type: 'begin_review' }
  | { type: 'leave_review' }
  | { type: 'enable'; at: number; mode: StartingMode }
  | { type: 'pause' }
  | { type: 'resume' }
  | { type: 'stop' };

export interface ConsentState {
  state: CollectionState;
  /** Earliest time any activity may be collected; set at each Enable. */
  consentEpoch?: number;
  startingMode?: StartingMode;
}

export class InvalidTransition extends Error {
  constructor(from: CollectionState, event: ConsentEvent['type']) {
    super(`cannot ${event} while ${from}`);
    this.name = 'InvalidTransition';
  }
}

export const INITIAL: ConsentState = { state: 'installed_off' };

export function transition(current: ConsentState, event: ConsentEvent): ConsentState {
  const { state } = current;
  switch (event.type) {
    case 'signed_out':
      return { state: 'installed_off' };
    case 'signed_in':
      if (state === 'installed_off' || state === 'stopped') return { state: 'signed_in' };
      break;
    case 'begin_review':
      if (state === 'signed_in' || state === 'stopped') return { state: 'reviewing' };
      if (state === 'reviewing') return current;
      break;
    case 'leave_review':
      if (state === 'reviewing') return { state: 'signed_in' };
      break;
    case 'enable':
      if (state === 'reviewing') {
        if (current.consentEpoch !== undefined && event.at <= current.consentEpoch) {
          throw new Error('a new consent epoch must be later than the previous one');
        }
        return { state: 'enabled', consentEpoch: event.at, startingMode: event.mode };
      }
      break;
    case 'pause':
      if (state === 'enabled') return { ...current, state: 'paused' };
      if (state === 'paused') return current;
      break;
    case 'resume':
      if (state === 'paused') return { ...current, state: 'enabled' };
      if (state === 'enabled') return current;
      break;
    case 'stop':
      if (state === 'enabled' || state === 'paused') return { ...current, state: 'stopped' };
      if (state === 'stopped') return current;
      break;
  }
  throw new InvalidTransition(state, event.type);
}

/** True only when activity may be observed and collected. */
export function isCollecting(state: CollectionState): boolean {
  return state === 'enabled';
}
