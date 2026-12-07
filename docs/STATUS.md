# Current status

**2026-12-07 · M1 deterministic intake · Verified locally, ready for review**

The local upload page and M1 POST/GET API save a workspace-scoped result with the versioned fee snapshot, minor-unit amount, receipt currency, payment reference, exact page evidence, and findings. Identical replays return the original ID and changed input returns 409. Six parallel requests produced one 201, five 200s, and one committed submission, extraction, and finding. Chromium dropped a response after the first 201 committed and retried with the same key. The 200 replay opened the original result. A valid raster-only receipt returned `needs_review` with `unreadable_document` and null fields. Payment dates and windows are deferred and `paid_on` stays null.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, Postgres 17.9 in a disposable container, and Playwright Chromium Headless Shell 159.0.8154.6. Database URLs used the dev and test databases in [.env.example](../.env.example). The browser download and test used `PLAYWRIGHT_BROWSERS_PATH=.local/playwright`.

| Command | Outcome |
|---|---|
| `uv sync --locked` | Lock resolved and environment synced |
| `uv run --locked alembic upgrade head` | Passed against the development database |
| `uv run --locked alembic current` | `0002_seed_training_fees (head)` |
| `uv run --locked playwright install chromium` | Installed locked Chromium |
| `uv run --locked pytest` | 30 passed, 0 skipped in 6.29 seconds. Includes 13 unit, 16 real Postgres integration, and 1 browser test. The test database passed upgrade, downgrade, and re-upgrade. |
| `uv run --locked ruff check .` | All checks passed |
| `uv run --locked ruff format --check .` | 42 files already formatted |
| `uv run --locked mypy` | No issues in 25 source files |
| `git diff --check` | Passed |

GitHub Actions was added with the same checks and a Postgres service. A hosted run is pending publication by a reviewer. Native Windows execution of the documented setup was outside this Linux verification. M1 is for local synthetic use with the fixed demo workspace.

**Next task:** Review the M1 diff against the intake contract and local verification evidence.
