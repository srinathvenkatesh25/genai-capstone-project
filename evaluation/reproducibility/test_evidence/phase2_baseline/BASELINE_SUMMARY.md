# Checkpoint 4 baseline: offline test suite

- Date: 2026-11-28T14:38:48.171545-06:00
- Branch / commit: checkpoint-4 @ 57d3daa (= origin/checkpoint-3)
- Command: `app/.venv/bin/pytest -q --ignore=tests/test_session.py`
- Python 3.11.15 (app/.venv), macOS 26.6.2

| Metric | Value |
|---|---|
| Collected (offline) | 268 |
| Passed | 268 |
| Failed | 0 |
| Errors | 0 |
| Skipped | 0 |
| Duration | 18.52 s |

Full suite collects 275 (adds 7 real-Chrome tests in tests/test_session.py, not run here).
Raw output: offline-pytest.log; per-test results and timings: offline-junit.xml.

## Frontend checks (app/frontend)

| Check | Command | Result |
|---|---|---|
| Route types | `npx next typegen` | exit 0 |
| TypeScript | `npx tsc --noEmit` | exit 0, no errors |
| Lint | `npm run lint` (eslint) | exit 0, no warnings |

## Environment
Node 22.23.3, npm 10.9.9, Next.js 16.3.8, Chrome 158.0.8127.37,
Playwright 1.65.2 with Chromium for Testing 159.0.8154.6. app/.env created from template; all API keys empty.
