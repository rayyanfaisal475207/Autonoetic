/**
 * Background service worker. All wiring lives in `src/background/main.ts`.
 *
 * Until consent (M08) and the privacy gate (M12) exist, the worker observes nothing and sends
 * nothing: it only answers the UI's status requests.
 */
import { startBackground } from '../src/background/main';

export default defineBackground({
  type: 'module',
  main() {
    startBackground();
  },
});
