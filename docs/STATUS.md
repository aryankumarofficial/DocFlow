# Current status

**2026-12-07 · M2.2 cross-registration reference reuse · Verified locally, ready for diff review**

M2.2 starts from M2.1 on `main` at `b642b16`. New intake claims exact extracted references by workspace and the server-selected training provider namespace. An attempt for another registration saves a `reused_reference` finding with the current receipt's evidence and returns `needs_review`. Identical replays return the original saved response. M2 remains open for replacement uploads.

Migration `0004_payment_reference_claims` backfills the earliest owner of each reference, breaking tied creation times by ascending submission ID. Existing results and review decisions remain as saved. Stop the local intake process during the upgrade so the backfill sees all committed submissions.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, Postgres 17.12 in a disposable container, and Playwright Chromium Headless Shell 159.0.8154.6.

| Command or check | Outcome |
|---|---|
| `uv run --locked pytest tests/integration/test_reference_claims.py` | Seven passed with real Postgres. Covered same-registration reuse and replay, cross-registration evidence and case/zero preservation, workspace and provider isolation, missing and ambiguous references, migration compatibility, and atomic rollback. Two concurrent requests produced one claim and one `reused_reference` finding. |
| `uv run --locked alembic upgrade head` and `uv run --locked alembic current` | Reached `0004_payment_reference_claims (head)` with two colliding records created by the M2.1 app. Both historical responses and replays remained identical. New attempts confirmed the earliest registration owned the reference. |
| `uv run --locked pytest` | 44 passed, 0 skipped in 14.18 seconds, including the prior M1 and M2.1 tests. The new browser test confirmed the finding and the page-2 excerpt in the reviewer desk. The Postgres test fixtures passed migration upgrade, downgrade, and re-upgrade. |
| `uv run --locked ruff check .` and `uv run --locked ruff format --check .` | Passed, 51 files formatted |
| `uv run --locked mypy` | Passed, 33 source files checked |
| `git diff --check` | Passed |

**Next task** Implement the local replacement upload flow for submissions in `replacement_requested` state while preserving decision history.
