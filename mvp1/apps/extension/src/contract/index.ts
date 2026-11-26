/**
 * The extension's view of ext-contract 1.0.0 (plan module M01).
 *
 * Types and validators are generated from the shared JSON Schemas by `npm run gen:contract`.
 * Every payload the extension sends must pass `assertValid` first (plan M10), and every
 * response is checked with `check` before it is trusted.
 *
 * AJV checks structure, formats (uuid, date-time with a time zone), patterns and limits.
 * A few cross-field rules live only in the Python models (for example "content_version_id is the
 * sha256 of readable_text" and "event IDs are UUIDv7"); the extension enforces those where it
 * builds the payloads, and the backend re-checks them.
 */
import type { ErrorObject, ValidateFunction } from 'ajv';
import * as generated from './validators.gen.js';

export * from './types.gen';

export type ContractCheck<T> = { ok: true; value: T } | { ok: false; errors: string[] };

export class ContractViolation extends Error {
  readonly errors: readonly string[];

  constructor(contract: string, errors: readonly string[]) {
    super(`${contract} violates ext-contract: ${errors.join('; ')}`);
    this.name = 'ContractViolation';
    this.errors = errors;
  }
}

function describe(errors: readonly ErrorObject[] | null | undefined): string[] {
  return (errors ?? []).map((error) => {
    const where = error.instancePath === '' ? '(root)' : error.instancePath;
    const extra =
      error.keyword === 'additionalProperties'
        ? ` "${String((error.params as { additionalProperty?: unknown }).additionalProperty)}"`
        : '';
    return `${where} ${error.message ?? error.keyword}${extra}`;
  });
}

/** Validate `value`; never throws. */
export function check<T>(validate: ValidateFunction<T>, value: unknown): ContractCheck<T> {
  if (validate(value)) {
    return { ok: true, value };
  }
  return { ok: false, errors: describe(validate.errors) };
}

/** Validate `value` and return it typed, or throw a `ContractViolation`. */
export function assertValid<T>(validate: ValidateFunction<T>, value: unknown, contract: string): T {
  const result = check(validate, value);
  if (!result.ok) {
    throw new ContractViolation(contract, result.errors);
  }
  return result.value;
}

export const validators = generated;
