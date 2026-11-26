/**
 * The shared ext-contract fixtures (plan module M02) give the same answer in the extension's
 * AJV validators as in the backend's Pydantic models. `expect.ajv` differs from
 * `expect.schema` only for cross-field rules JSON Schema cannot express; those are enforced
 * where the extension builds payloads and re-checked by the backend.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { ValidateFunction } from 'ajv';
import { describe, expect, it } from 'vitest';
import { check, validators } from '../../src/contract';

const FIXTURES = fileURLToPath(
  new URL('../../../../packages/contracts-py/fixtures/ext/', import.meta.url),
);

interface Fixture {
  id: string;
  contract: string;
  payload: unknown;
  expect: { schema: 'valid' | 'invalid'; ajv: 'valid' | 'invalid' };
}

const fixtures: Fixture[] = readdirSync(FIXTURES)
  .filter((name) => name.endsWith('.json'))
  .sort()
  .map((name) => JSON.parse(readFileSync(join(FIXTURES, name), 'utf8')) as Fixture);

/** "ext-metadata-event" -> validators.validateMetadataEvent */
function validatorFor(contract: string): ValidateFunction<unknown> {
  const name = `validate${contract
    .replace(/^ext-/, '')
    .split('-')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join('')}`;
  const validate = (validators as Record<string, ValidateFunction<unknown> | undefined>)[name];
  if (!validate) throw new Error(`no generated validator ${name} for ${contract}`);
  return validate;
}

describe('shared ext-contract fixtures', () => {
  it('are present', () => {
    expect(fixtures.length).toBeGreaterThanOrEqual(25);
  });

  it.each(fixtures.map((f) => [f.id, f] as const))('%s', (_id, fixture) => {
    const result = check(validatorFor(fixture.contract), fixture.payload);
    expect(result.ok ? 'valid' : 'invalid').toBe(fixture.expect.ajv);
  });

  it('only marks cross-field rules as differing between AJV and Pydantic', () => {
    const differing = fixtures.filter((f) => f.expect.ajv !== f.expect.schema).map((f) => f.id);
    expect(differing.sort()).toEqual([
      'content-hash-mismatch',
      'deletion-site-with-url',
      'feedback-without-target',
      'metadata-only-with-content-id',
    ]);
  });
});
