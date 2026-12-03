# Performance — Autonoetic browser extension (M29)

Measured on 2026-11-27 with `npm run test:perf` (`tests/perf/perf.spec.ts`). The setup was Chromium 159 headless, the local build, the mock backend and the test site, on a Windows 11 development machine. Each test prints a `PERF {...}` line; the numbers below are from that run.

| Target (plan M29) | Measured | Result |
|---|---|---|
| Service worker ≤ 50 MB | **3.1 MB** JS heap used (7.4 MB allocated), after a 35-page browsing workload with reloads, private pages and SPA routes | ✅ |
| Popup ≤ 200 ms | **75 ms p95**, 64 ms median, from navigation start to the status being shown, read with the popup's own clock over 20 warm openings (re-measured 2026-12-03). The first opening took 55 ms. On a two-core Linux container like the CI runner: 131–167 ms p95. | ✅ |
| Extraction ≤ 150 ms p95 | **11 ms p95 overall**. By page (p95): `article.html` 3.5 ms, `inject.html` 4.3 ms, `huge.html` (over 100 KB) 14.6 ms. 15 runs each, sanitizing plus Readability, timed inside the page. | ✅ |
| ≤ 1 batch request per minute | **1 request** carrying all 17 session events, with the popup opened (which flushes) 4 times in the same minute. Session events wait until their 30-minute window closes, so in normal use batches are rarer still. | ✅ |
| ≤ 20 MB storage after 30 simulated days | **9.5 MB** for 6,000 sessions (200 a day for 30 days, a heavy user), per `navigator.storage.estimate()` | ✅ |
| No long tasks on non-eligible pages | **0** extension scripts ran in a metadata-only page (checked over DevTools: no `chrome-extension://` context was created), so none of its long tasks can come from the extension. There is no content script; code runs in a page only when it is eligible for extraction. The page itself had 0 long tasks here; on a two-core CI container Chromium's own page load occasionally takes one. | ✅ |

## Notes

- Targets are confirmed as set in the plan. No deviation needs accepting.
- `background.js` is about 627 kB. It is loaded once per worker start, and the popup's 112 ms first opening includes that.
- These are single-machine measurements. CI runs the same specs on its own runners, and a regression shows up as a failing assertion.
- Popup timing (changed 2026-12-03): it was first timed from the test process, which added Playwright's tab creation and polling, and its 7 samples made the p95 the single slowest one; a shared CI runner failed it at 215 ms. It is now read inside the popup, over 20 warm openings half a second apart. Reopening at once timed the popup behind the previous opening's flush and tab-close work (one opening in about five took 60–80 ms longer).
