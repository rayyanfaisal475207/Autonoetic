/**
 * Background service worker.
 *
 * M00 ships an empty worker on purpose: the extension observes nothing and sends nothing until the
 * consent flow (M08) and the privacy gate (M12) exist. Later modules register their listeners here.
 */
export default defineBackground({
  type: 'module',
  main() {
    // Intentionally empty until M05 (runtime core).
  },
});
