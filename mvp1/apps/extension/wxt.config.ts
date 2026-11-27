import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'wxt';
import devKey from './config/dev-extension-key.json';
import { environmentForMode, hostPermissionFor, resolveApiOrigin, resolveWebAppOrigin } from './src/config/environments';

/**
 * Build configuration for the Autonoetic extension (plan module M00).
 *
 * The manifest is the approved least-privilege set (plan §9.1). Any change to it must also update
 * tests/manifest/approved-permissions.json, and `npm run check:manifest` fails until it does.
 */
export default defineConfig({
  modules: ['@wxt-dev/module-react'],
  manifestVersion: 3,
  manifest: ({ mode }) => {
    const apiOrigin = resolveApiOrigin(mode, process.env.AUTONOETIC_API_ORIGIN);
    return {
      name: 'Autonoetic',
      description:
        'Privacy-first memory for your Autonoetic assistant. Collection stays off until you enable it.',
      minimum_chrome_version: '120',
      permissions: ['storage', 'tabs', 'idle', 'alarms', 'identity', 'scripting', 'activeTab'],
      host_permissions: [hostPermissionFor(apiOrigin)],
      optional_host_permissions: ['https://*/*', 'http://*/*'],
      incognito: 'not_allowed',
      content_security_policy: {
        extension_pages: "script-src 'self'; object-src 'self'",
      },
      // Pins the development extension ID (and so the OAuth redirect URL). The Chrome Web Store
      // assigns its own ID and does not accept a `key`, so pilot builds leave it out.
      ...(mode === 'pilot' ? {} : { key: devKey.publicKey }),
    };
  },
  vite: (env) => ({
    plugins: [tailwindcss()],
    define: {
      __AUTONOETIC_API_ORIGIN__: JSON.stringify(
        resolveApiOrigin(env.mode, process.env.AUTONOETIC_API_ORIGIN),
      ),
      __AUTONOETIC_ENVIRONMENT__: JSON.stringify(environmentForMode(env.mode)),
      __AUTONOETIC_WEB_APP_ORIGIN__: JSON.stringify(
        resolveWebAppOrigin(env.mode, process.env.AUTONOETIC_WEB_APP_ORIGIN, resolveApiOrigin(env.mode, process.env.AUTONOETIC_API_ORIGIN)),
      ),
    },
  }),
});
