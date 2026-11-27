import { describe, expect, it } from 'vitest';
import {
  DEFAULT_LOCAL_API_ORIGIN,
  environmentForMode,
  hostPermissionFor,
  resolveApiOrigin,
  resolveWebAppOrigin,
  DEFAULT_LOCAL_WEB_APP_ORIGIN,
  validateApiOrigin,
} from './environments';

describe('environmentForMode', () => {
  it('maps the WXT dev and default build modes to the local environment', () => {
    expect(environmentForMode('development')).toBe('local');
    expect(environmentForMode('production')).toBe('local');
    expect(environmentForMode('staging')).toBe('staging');
    expect(environmentForMode('pilot')).toBe('pilot');
  });

  it('rejects unknown modes instead of guessing', () => {
    expect(() => environmentForMode('prod')).toThrow(/Unknown build mode/);
  });
});

describe('resolveApiOrigin', () => {
  it('defaults local builds to the mock backend', () => {
    expect(resolveApiOrigin('production', undefined)).toBe(DEFAULT_LOCAL_API_ORIGIN);
    expect(resolveApiOrigin('development', '   ')).toBe(DEFAULT_LOCAL_API_ORIGIN);
  });

  it('requires an explicit origin for staging and pilot', () => {
    expect(() => resolveApiOrigin('staging', undefined)).toThrow(/AUTONOETIC_API_ORIGIN must be set/);
    expect(() => resolveApiOrigin('pilot', '')).toThrow(/AUTONOETIC_API_ORIGIN must be set/);
  });

  it('accepts an https origin and returns it without a trailing slash', () => {
    expect(resolveApiOrigin('pilot', 'https://api.example.org')).toBe('https://api.example.org');
    expect(resolveApiOrigin('staging', 'https://api.example.org/')).toBe('https://api.example.org');
  });
});

describe('validateApiOrigin', () => {
  it('allows http only on loopback hosts in local builds', () => {
    expect(validateApiOrigin('local', 'http://127.0.0.1:8000')).toBe('http://127.0.0.1:8000');
    expect(validateApiOrigin('local', 'http://localhost:8790')).toBe('http://localhost:8790');
    expect(() => validateApiOrigin('local', 'http://example.org')).toThrow(/loopback/);
    expect(() => validateApiOrigin('pilot', 'http://127.0.0.1:8000')).toThrow(/must use https/);
  });

  it('rejects paths, queries, fragments, credentials and invalid URLs', () => {
    expect(() => validateApiOrigin('pilot', 'https://api.example.org/ext/v1')).toThrow(/origin only/);
    expect(() => validateApiOrigin('pilot', 'https://api.example.org/?x=1')).toThrow(/origin only/);
    expect(() => validateApiOrigin('pilot', 'https://api.example.org/#a')).toThrow(/origin only/);
    expect(() => validateApiOrigin('pilot', 'https://user:pw@api.example.org')).toThrow(/credentials/);
    expect(() => validateApiOrigin('pilot', 'not a url')).toThrow(/not a valid URL/);
  });
});

describe('hostPermissionFor', () => {
  it('drops the port, because match patterns cannot carry one', () => {
    expect(hostPermissionFor('http://127.0.0.1:8790')).toBe('http://127.0.0.1/*');
    expect(hostPermissionFor('https://api.example.org')).toBe('https://api.example.org/*');
  });
});

describe('resolveWebAppOrigin', () => {
  it('uses the local web app in local builds and the API origin elsewhere, unless overridden', () => {
    expect(resolveWebAppOrigin('production', undefined, 'http://127.0.0.1:8790')).toBe(DEFAULT_LOCAL_WEB_APP_ORIGIN);
    expect(resolveWebAppOrigin('pilot', undefined, 'https://api.autonoetic.example')).toBe('https://api.autonoetic.example');
    expect(resolveWebAppOrigin('pilot', 'https://app.autonoetic.example/', 'https://api.autonoetic.example')).toBe('https://app.autonoetic.example');
  });

  it('validates an override like the API origin', () => {
    expect(() => resolveWebAppOrigin('pilot', 'http://app.example', 'https://api.example')).toThrow(/https/);
    expect(() => resolveWebAppOrigin('staging', 'https://app.example/path', 'https://api.example')).toThrow(/origin only/);
  });
});
