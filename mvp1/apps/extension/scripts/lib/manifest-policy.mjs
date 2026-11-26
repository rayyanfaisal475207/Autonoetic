/**
 * Compare a built manifest with the approved permission policy (plan M00, §9.1).
 * Returns a list of human-readable violations; an empty list means the manifest is approved.
 */

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]']);

/** @param {unknown} value */
const sorted = (value) => (Array.isArray(value) ? [...value].map(String).sort() : []);

/** @param {string[]} a @param {string[]} b */
const sameList = (a, b) => a.length === b.length && a.every((item, i) => item === b[i]);

/**
 * @param {string} pattern
 * @returns {string | null} a reason if the host permission is not acceptable
 */
function hostPermissionProblem(pattern) {
  const match = /^(https?):\/\/([^/]+)\/\*$/.exec(pattern);
  if (!match) {
    return `host permission ${JSON.stringify(pattern)} must look like scheme://host/*`;
  }
  const [, scheme, host] = match;
  if (host.includes('*')) {
    return `host permission ${JSON.stringify(pattern)} must name one API host, not a wildcard`;
  }
  if (scheme === 'http' && !LOOPBACK_HOSTS.has(host)) {
    return `host permission ${JSON.stringify(pattern)} uses http on a non-loopback host`;
  }
  return null;
}

/**
 * @param {Record<string, any>} manifest the built manifest.json
 * @param {Record<string, any>} policy tests/manifest/approved-permissions.json
 * @returns {string[]}
 */
export function checkManifest(manifest, policy) {
  const errors = [];

  if (manifest.manifest_version !== policy.manifest_version) {
    errors.push(`manifest_version is ${manifest.manifest_version}, expected ${policy.manifest_version}`);
  }
  if (manifest.minimum_chrome_version !== policy.minimum_chrome_version) {
    errors.push(
      `minimum_chrome_version is ${JSON.stringify(manifest.minimum_chrome_version)}, expected ${JSON.stringify(policy.minimum_chrome_version)}`,
    );
  }

  const permissions = sorted(manifest.permissions);
  for (const permission of permissions) {
    if (policy.forbidden_permissions.includes(permission)) {
      errors.push(`forbidden permission ${JSON.stringify(permission)}`);
    }
  }
  if (!sameList(permissions, sorted(policy.permissions))) {
    errors.push(
      `permissions are [${permissions.join(', ')}], approved set is [${sorted(policy.permissions).join(', ')}]`,
    );
  }

  const optionalHosts = sorted(manifest.optional_host_permissions);
  if (!sameList(optionalHosts, sorted(policy.optional_host_permissions))) {
    errors.push(
      `optional_host_permissions are [${optionalHosts.join(', ')}], approved set is [${sorted(policy.optional_host_permissions).join(', ')}]`,
    );
  }

  const hosts = Array.isArray(manifest.host_permissions) ? manifest.host_permissions : [];
  if (hosts.length === 0 || hosts.length > policy.max_host_permissions) {
    errors.push(
      `host_permissions must contain exactly ${policy.max_host_permissions} API origin, found ${hosts.length}`,
    );
  }
  for (const host of hosts) {
    if (policy.forbidden_permissions.includes(host)) {
      errors.push(`forbidden host permission ${JSON.stringify(host)}`);
      continue;
    }
    const problem = hostPermissionProblem(String(host));
    if (problem) {
      errors.push(problem);
    }
  }

  if (manifest.incognito !== policy.incognito) {
    errors.push(`incognito is ${JSON.stringify(manifest.incognito)}, expected ${JSON.stringify(policy.incognito)}`);
  }

  const csp = manifest.content_security_policy?.extension_pages;
  if (csp !== policy.content_security_policy.extension_pages) {
    errors.push(
      `content_security_policy.extension_pages is ${JSON.stringify(csp)}, expected ${JSON.stringify(policy.content_security_policy.extension_pages)}`,
    );
  }

  for (const key of policy.forbidden_keys) {
    if (key in manifest) {
      errors.push(`forbidden manifest key ${JSON.stringify(key)}`);
    }
  }

  return errors;
}
