# Current status

**2026-12-07 · M2.1 local reviewer workflow · Verified locally, ready for diff review**

M2.1 starts from M1 on `main` at `bc050d4`. The opt-in loopback reviewer can filter the demo workspace inbox, page in stable newest-first order, and inspect saved M1 fee values, evidence, and findings. Approve, reject, and request replacement update the review state and append an audit entry in the same Postgres transaction. Reject and request replacement require a note. A competing decision at the same revision received 409 and left exactly one audit entry. The original M1 intake and saved-read payloads still report the automated result and original snapshot.

M2 remains open. Cross-registration duplicates and replacement uploads remain outside M2.1.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, disposable Postgres 17.12, and Playwright Chromium Headless Shell 159.0.8154.6. The standalone M1 run used system Chromium 156.0.8078.79.

| Command or check | Outcome |
|---|---|
| `uv sync --locked` | Passed |
| `uv run --locked alembic upgrade head` and `alembic current` | Reached `0003_reviewer_decisions (head)` with a submission created using the M1 application and schema. It appeared as pending at revision 0, accepted a decision, and kept its original M1 response. The test fixture also passed upgrade, downgrade, and re-upgrade. |
| `uv run --locked playwright install chromium` | Installed locked Chromium |
| Existing M1 unit, Postgres integration, and browser tests | 30 passed, 0 skipped |
| `uv run --locked pytest` | 36 passed, 0 skipped in 10.24 seconds. Includes five new Postgres tests covering access boundaries, pagination, note validation, append-only history, competing decisions, and rollback on audit insert failure. The new browser test uploads a synthetic receipt, finds it in the inbox, saves a replacement request, and verifies stale-state refresh from another tab. |
| `uv run --locked ruff check .` and `uv run --locked ruff format --check .` | Passed, 48 files formatted |
| `uv run --locked mypy` | Passed, 31 source files checked |
| `git diff --check` | Passed |

**Next task** Implement workspace-scoped cross-registration reference reuse detection with a real Postgres race test.
