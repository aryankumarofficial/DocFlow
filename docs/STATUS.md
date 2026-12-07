# Current status

**2026-12-07 · M2.3 local replacement uploads · Verified locally, ready for diff review**

M2.3 starts from `main` at `3936dc9`, after PR #3. A local reviewer can upload a replacement PDF for the current request revision and review the new pending attempt. The server copies registration details and the saved fee snapshot, runs the receipt checks on the new PDF, and links the two attempts in the reviewer desk. The original evidence, result, and decisions remain available.

Migration `0005_replacement_links` preserves existing requests. It enforces one replacement per request revision and keeps the link in the transaction that saves the new attempt. An identical replay returns the saved replacement ID after the original or replacement has been reviewed again. Changed input under the same key returns 409.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, disposable Postgres 17.9, and Playwright Chromium Headless Shell 159.0.8154.6.

| Command or check | Outcome |
|---|---|
| `uv run --locked pytest tests/integration/test_reviews.py` | 13 passed with real Postgres. Covered reviewer access, workspace isolation, stale and ineligible requests, migration from M2.2 with an existing request, preserved history, fee snapshots, replay, and rollback after a failed link insert. Two simultaneous keys created one replacement. Two simultaneous identical requests returned the same ID. |
| `uv run --locked pytest tests/e2e/test_upload.py -k linked_replacement` | Passed. The browser requested a replacement, retried after a lost response, reviewed and approved the same replacement, and followed the links to verify the original history. |
| `uv run --locked pytest` | 53 passed, 0 skipped. Includes the M1 and M2.1 regressions, the M2.2 reference race and browser test, and replacement checks for both same-registration reference reuse and cross-registration flags. |
| `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy`, and `git diff --check` | Passed. |

The milestone's inbox, decision history, reference reuse race, replacement flow, visibility, access, and upload-to-decision demonstration passed locally. Hosted CI has not been run for this diff.

**Next task** Build a held-out synthetic receipt set and record the deterministic extraction baseline for M3.
