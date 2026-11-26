/**
 * Importance bands (plan module M20; extension spec §10). Pure.
 *
 *   0–30 low · 31–60 medium · 61–80 important · 81–100 very important
 *
 * The upper bounds come from central config (`bands`). Only pages above the medium band, or
 * saved pages, may ever be considered for content extraction: a low or medium score never
 * triggers it.
 */

export type Band = 'low' | 'medium' | 'important' | 'very_important';

export interface Bands {
  low_max: number;
  medium_max: number;
  important_max: number;
}

export const SPEC_BANDS: Bands = { low_max: 30, medium_max: 60, important_max: 80 };

/** Config bands, falling back to the spec's unless they are valid and in order. */
export function bandsFrom(config: Partial<Bands> | undefined): Bands {
  const bands = { ...SPEC_BANDS, ...config };
  const ok = (v: number) => Number.isInteger(v) && v >= 0 && v <= 100;
  if (ok(bands.low_max) && ok(bands.medium_max) && ok(bands.important_max) && bands.low_max < bands.medium_max && bands.medium_max < bands.important_max) {
    return bands;
  }
  return { ...SPEC_BANDS };
}

export function bandOf(score: number, bands: Bands = SPEC_BANDS): Band {
  if (score <= bands.low_max) return 'low';
  if (score <= bands.medium_max) return 'medium';
  if (score <= bands.important_max) return 'important';
  return 'very_important';
}

/** Only important / very important pages, or saved ones, may be considered for extraction. */
export function scoreAllowsExtraction(score: number, saved: boolean, bands: Bands = SPEC_BANDS): boolean {
  return saved || score > bands.medium_max;
}

export const BAND_LABELS: Record<Band, string> = {
  low: 'Low',
  medium: 'Medium',
  important: 'Important',
  very_important: 'Very important',
};
