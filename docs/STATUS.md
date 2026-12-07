# Current status

**2026-12-07 · M3.2 optional extraction fallback · Verified locally, ready for diff review**

M3.2 starts from `main` at `156b598302578378b61cdeb0574ce4e061f0fdbb`. Fallback is off by default. Injecting a fake adapter enables the same extraction path for initial and replacement uploads. The adapter receives the candidate schema and up to five numbered receipt text pages capped at 4,000 characters each. Each recovered field requires strict types and an exact payment-labeled excerpt on the stated page. Canonical values use integer minor units, uppercase currency, and references with case and leading zeros preserved. Trusted fee and reference reuse checks remain in the intake workflow. [Fallback contract](AI-EVALUATION.md#m32-optional-extraction-fallback)

The opt-in context check runs before calling the adapter, including when all baseline fields are present. On three new synthetic cases, a conflicting amount, a conflicting reference, and a prior-payment heading each yielded `checks_passed` with the default path and `needs_review` with `ambiguous_payment_context` when enabled. Each opt-in case withheld all candidate fields and made zero adapter calls. The valid mock recovered `49900`, `INR`, and `000Ab7` with cited evidence. Wrong-page and irrelevant quotes left the affected fields unknown. Malformed output, timeout, and provider failure each saved `needs_review` with `extraction_fallback_failed`. Replays returned the saved result and did not call the adapter again.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, pypdf 6.21.4, disposable Postgres 16.2, and Chromium 156.0.8078.79. Commands ran from the repository root with `UV_CACHE_DIR=/tmp/docflow-uv-cache`.

| Command | Outcome |
|---|---|
| `TEST_DATABASE_URL=postgresql+psycopg://docflow@127.0.0.1:55432/postgres uv run --locked pytest tests/unit/test_extraction_fallback.py tests/integration/test_fallback_intake.py` | 32 passed, 0 skipped. |
| `TEST_DATABASE_URL=postgresql+psycopg://docflow@127.0.0.1:55432/postgres CHROMIUM_EXECUTABLE=/usr/bin/chromium uv run --locked pytest` | 101 passed, 0 skipped, including Postgres integration and Chromium browser tests. |
| `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy`, and `git diff --check` | Passed. |

Hosted CI is pending. Context checks cover a limited set of payment labels and explicit historical markers in the PDF text layer. M3.2 used synthetic development fixtures and mocked responses. The eight frozen comparison cases were reserved for later fallback comparison. M3 remains open. [M3.1 baseline report](M3.1-BASELINE.md)

**Next task** After diff review, run the held-out M3 comparison and report field accuracy, evidence support, and manual-review outcomes against the frozen M3.1 baseline.
