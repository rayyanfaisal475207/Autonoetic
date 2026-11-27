/**
 * Runtime build configuration. Values are injected at build time by `wxt.config.ts` (Vite `define`).
 * Only the API origin, the web app origin and the environment name are injected. No secret may
 * ever be added here.
 */
import type { Environment } from './environments';

declare const __AUTONOETIC_API_ORIGIN__: string;
declare const __AUTONOETIC_ENVIRONMENT__: Environment;
declare const __AUTONOETIC_WEB_APP_ORIGIN__: string;

export const API_ORIGIN: string = __AUTONOETIC_API_ORIGIN__;
export const ENVIRONMENT: Environment = __AUTONOETIC_ENVIRONMENT__;
/** Only for links to the web app's memory and identity pages (D04 fallback). */
export const WEB_APP_ORIGIN: string = __AUTONOETIC_WEB_APP_ORIGIN__;
