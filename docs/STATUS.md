# Current status

**2026-12-07 · M3.1 deterministic extraction baseline · Verified locally, ready for diff review**

M3.1 starts from `main` at `e4e34b4155dffdd703c63b2c07a91190de62e9ec`, after PR #4. The frozen `m3.1-v1` dataset contains 10 development PDFs from two layout families and 8 PDFs from a separate, held-out billing statement family. It includes image-only receipts, missing and conflicting fields, USD and EUR, and genuine text that can be mistaken for a paid amount or payment reference. The extractor and receipt rules ran unchanged.

The [baseline report](M3.1-BASELINE.md) records denominators, per-field scores, evidence support and expected versus observed check outcomes. Development exact match was 10/10 for all three fields. Held-out exact match was 3/8 for amount, 5/8 for currency and 3/8 for reference. The held-out manual-review rate matched the expected 5/8 in aggregate, but the extractor passed two cases that should have gone to review. All 13 held-out non-null excerpts appeared on their stated pages, and only 8 supported the predicted field in context.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, pypdf 6.21.4, disposable Postgres 17.12 and Chromium 156.0.8078.79. Commands ran from the repository root with `UV_CACHE_DIR=/tmp/docflow-uv-cache`.

| Command | Outcome |
|---|---|
| `uv run --locked python -m evaluation.baseline --output-dir /tmp/docflow-m3.1` | Rebuilt all 18 PDFs, verified the frozen manifest SHA-256, and generated labels, per-case observations and the split report. |
| `uv run --locked python -m evaluation.baseline --output-dir /tmp/docflow-m3.1-repeat` and `diff -qr /tmp/docflow-m3.1 /tmp/docflow-m3.1-repeat` | Outputs matched byte for byte. |
| `uv run --locked pytest tests/unit/test_evaluation.py` | 16 passed. Covered reproducibility, split separation, true image-only PDFs, typed exact match, evidence, metric denominators and report output. |
| `TEST_DATABASE_URL=postgresql+psycopg://docflow@127.0.0.1:55432/postgres CHROMIUM_EXECUTABLE=/usr/bin/chromium uv run --locked pytest` | 69 passed, 0 skipped, including the existing Postgres integration and browser suite. |
| `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy`, and `git diff --check` | Passed. |

The sample is synthetic, uses one fee and one held-out family, and scores the PDF text layer. Image-only cases expect null fields. `paid_on` stays deferred. Check outcomes cover isolated receipt checks. Hosted CI and the optional fallback are pending. M3 remains open.

**Next task** Implement the optional extraction fallback boundary and verify it with mocked responses on development layouts.
