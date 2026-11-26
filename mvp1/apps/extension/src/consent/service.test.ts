import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { FakeClock, MINUTE } from '../core/clock';
import { STARTER_CATEGORIES } from '../core/privacy/starter-list';
import { closeDb, local } from '../storage';
import { CONSENT_VERSION, ConsentService } from './service';

let clock: FakeClock;
let granted: boolean;
const service = () => new ConsentService({ clock, hasFullAccess: async () => granted });

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  granted = false;
});

async function reviewing(s: ConsentService) {
  await s.signedIn();
  await s.apply({ type: 'begin_review' });
}

describe('ConsentService', () => {
  it('starts off with every starter category on', async () => {
    const view = await service().get();
    expect(view).toMatchObject({ state: 'installed_off', collecting: false });
    expect(view.starterCategories).toEqual([...STARTER_CATEGORIES]);
  });

  it('sets the consent epoch and version at Enable', async () => {
    const s = service();
    await reviewing(s);
    const view = await s.enable({ mode: 'metadata_only', starterCategories: [...STARTER_CATEGORIES] });
    expect(view).toMatchObject({
      state: 'enabled',
      collecting: true,
      consentEpoch: clock.now(),
      consentVersion: CONSENT_VERSION,
      startingMode: 'metadata_only',
    });
    expect((await local.get('consent'))?.consentEpoch).toBe(clock.now());
  });

  it('falls back to metadata-only when page access was not granted', async () => {
    const s = service();
    await reviewing(s);
    expect((await s.enable({ mode: 'full', starterCategories: [] })).startingMode).toBe('metadata_only');
  });

  it('keeps full processing when page access was granted', async () => {
    granted = true;
    const s = service();
    await reviewing(s);
    expect((await s.enable({ mode: 'full', starterCategories: [] })).startingMode).toBe('full');
  });

  it('stores only known starter categories, once each', async () => {
    const s = service();
    await reviewing(s);
    const view = await s.enable({
      mode: 'metadata_only',
      starterCategories: ['webmail', 'webmail', 'bogus' as never, 'health'],
    });
    expect(view.starterCategories).toEqual(['webmail', 'health']);
  });

  it('cannot enable without review', async () => {
    const s = service();
    await s.signedIn();
    await expect(s.enable({ mode: 'metadata_only', starterCategories: [] })).rejects.toThrow(/cannot enable/);
  });

  it('re-enabling after a stop gets a new, later epoch', async () => {
    const s = service();
    await reviewing(s);
    const first = await s.enable({ mode: 'metadata_only', starterCategories: [] });
    await s.apply({ type: 'stop' });
    clock.advance(5 * MINUTE);
    await s.apply({ type: 'begin_review' });
    const second = await s.enable({ mode: 'metadata_only', starterCategories: [] });
    expect(second.consentEpoch).toBeGreaterThan(first.consentEpoch!);
  });

  it('signing in after sign-out returns to signed_in, never straight to collecting', async () => {
    const s = service();
    await reviewing(s);
    await s.enable({ mode: 'metadata_only', starterCategories: [] });
    await s.apply({ type: 'signed_out' });
    expect((await s.signedIn()).state).toBe('signed_in');
  });
});
