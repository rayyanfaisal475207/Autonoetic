import { describe, expect, it } from 'vitest';
import { INITIAL, InvalidTransition, isCollecting, transition, type ConsentEvent, type ConsentState } from './machine';

const at = (state: ConsentState['state'], extra: Partial<ConsentState> = {}): ConsentState => ({ state, ...extra });
const EPOCH = 1_764_583_200_000;

describe('collection state machine', () => {
  it('follows the onboarding path to enabled with a consent epoch', () => {
    let s = INITIAL;
    s = transition(s, { type: 'signed_in' });
    s = transition(s, { type: 'begin_review' });
    s = transition(s, { type: 'enable', at: EPOCH, mode: 'metadata_only' });
    expect(s).toEqual({ state: 'enabled', consentEpoch: EPOCH, startingMode: 'metadata_only' });
    expect(isCollecting(s.state)).toBe(true);
  });

  it('collects only while enabled', () => {
    for (const state of ['installed_off', 'signed_in', 'reviewing', 'paused', 'stopped'] as const) {
      expect(isCollecting(state)).toBe(false);
    }
  });

  it('pauses and resumes, keeping the epoch', () => {
    const enabled = at('enabled', { consentEpoch: EPOCH, startingMode: 'full' });
    const paused = transition(enabled, { type: 'pause' });
    expect(paused).toEqual({ state: 'paused', consentEpoch: EPOCH, startingMode: 'full' });
    expect(transition(paused, { type: 'resume' })).toEqual(enabled);
  });

  it('re-enabling after a stop needs review and a later epoch', () => {
    const stopped = transition(at('enabled', { consentEpoch: EPOCH, startingMode: 'full' }), { type: 'stop' });
    const reviewing = transition(stopped, { type: 'begin_review' });
    expect(() => transition({ ...reviewing, consentEpoch: EPOCH }, { type: 'enable', at: EPOCH, mode: 'full' })).toThrow(/later/);
    expect(transition(reviewing, { type: 'enable', at: EPOCH + 1, mode: 'metadata_only' })).toMatchObject({
      state: 'enabled',
      consentEpoch: EPOCH + 1,
    });
  });

  it('signing out always turns collection off', () => {
    for (const state of ['signed_in', 'reviewing', 'enabled', 'paused', 'stopped'] as const) {
      expect(transition(at(state, { consentEpoch: EPOCH }), { type: 'signed_out' })).toEqual({ state: 'installed_off' });
    }
  });

  it('leaving review goes back to signed in without collecting', () => {
    expect(transition(at('reviewing'), { type: 'leave_review' })).toEqual({ state: 'signed_in' });
  });

  it.each<[ConsentState['state'], ConsentEvent]>([
    ['installed_off', { type: 'enable', at: EPOCH, mode: 'full' }],
    ['installed_off', { type: 'begin_review' }],
    ['signed_in', { type: 'enable', at: EPOCH, mode: 'full' }],
    ['signed_in', { type: 'pause' }],
    ['reviewing', { type: 'pause' }],
    ['enabled', { type: 'enable', at: EPOCH, mode: 'full' }],
    ['enabled', { type: 'signed_in' }],
    ['paused', { type: 'begin_review' }],
    ['stopped', { type: 'resume' }],
    ['installed_off', { type: 'stop' }],
  ])('refuses %s + %o', (state, event) => {
    expect(() => transition(at(state), event)).toThrow(InvalidTransition);
  });
});
