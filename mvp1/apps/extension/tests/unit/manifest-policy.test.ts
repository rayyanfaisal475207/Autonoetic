import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { checkManifest } from '../../scripts/lib/manifest-policy.mjs';

const policy = JSON.parse(
  readFileSync(new URL('../manifest/approved-permissions.json', import.meta.url), 'utf8'),
);

function approvedManifest(): Record<string, unknown> {
  return {
    manifest_version: 3,
    name: 'Autonoetic',
    version: '0.1.0',
    minimum_chrome_version: '120',
    permissions: ['storage', 'tabs', 'idle', 'alarms', 'identity', 'scripting', 'activeTab'],
    host_permissions: ['http://127.0.0.1/*'],
    optional_host_permissions: ['https://*/*', 'http://*/*'],
    incognito: 'not_allowed',
    content_security_policy: { extension_pages: "script-src 'self'; object-src 'self'" },
    background: { type: 'module', service_worker: 'background.js' },
    action: { default_popup: 'popup.html' },
  };
}

describe('checkManifest', () => {
  it('accepts the approved manifest, in any permission order', () => {
    expect(checkManifest(approvedManifest(), policy)).toEqual([]);
    const reordered = { ...approvedManifest(), permissions: ['tabs', 'activeTab', 'storage', 'idle', 'alarms', 'identity', 'scripting'] };
    expect(checkManifest(reordered, policy)).toEqual([]);
  });

  it('accepts an https API host for staging and pilot builds', () => {
    const pilot = { ...approvedManifest(), host_permissions: ['https://api.example.org/*'] };
    expect(checkManifest(pilot, policy)).toEqual([]);
  });

  it.each(['history', 'cookies', 'webRequest', 'webNavigation', 'debugger', 'unlimitedStorage'])(
    'rejects the forbidden permission %s',
    (permission) => {
      const manifest = approvedManifest();
      manifest.permissions = [...(manifest.permissions as string[]), permission];
      expect(checkManifest(manifest, policy)).toContain(`forbidden permission "${permission}"`);
    },
  );

  it('rejects a missing approved permission', () => {
    const manifest = { ...approvedManifest(), permissions: ['storage', 'tabs'] };
    expect(checkManifest(manifest, policy).join('\n')).toMatch(/approved set is/);
  });

  it('rejects broad, extra or insecure host permissions', () => {
    const broad = { ...approvedManifest(), host_permissions: ['<all_urls>'] };
    expect(checkManifest(broad, policy).join('\n')).toMatch(/forbidden host permission/);
    const wildcard = { ...approvedManifest(), host_permissions: ['https://*/*'] };
    expect(checkManifest(wildcard, policy).join('\n')).toMatch(/not a wildcard/);
    const two = { ...approvedManifest(), host_permissions: ['https://a.example.org/*', 'https://b.example.org/*'] };
    expect(checkManifest(two, policy).join('\n')).toMatch(/exactly 1 API origin/);
    const plainHttp = { ...approvedManifest(), host_permissions: ['http://api.example.org/*'] };
    expect(checkManifest(plainHttp, policy).join('\n')).toMatch(/non-loopback/);
  });

  it('rejects incognito access, a weaker CSP and static content scripts', () => {
    expect(checkManifest({ ...approvedManifest(), incognito: 'spanning' }, policy).join('\n')).toMatch(/incognito/);
    const csp = { ...approvedManifest(), content_security_policy: { extension_pages: "script-src 'self' 'wasm-unsafe-eval'" } };
    expect(checkManifest(csp, policy).join('\n')).toMatch(/content_security_policy/);
    const scripts = { ...approvedManifest(), content_scripts: [{ matches: ['<all_urls>'], js: ['x.js'] }] };
    expect(checkManifest(scripts, policy)).toContain('forbidden manifest key "content_scripts"');
    const external = { ...approvedManifest(), externally_connectable: { matches: ['https://*/*'] } };
    expect(checkManifest(external, policy)).toContain('forbidden manifest key "externally_connectable"');
  });
});
