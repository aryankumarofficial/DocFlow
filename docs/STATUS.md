# Current status

**2026-12-08 · M3.4 current-payment review routing · Draft PR review**

Branch `m3.4-current-payment` starts at `dd9a36d3a9ca5ee174984f36e933179cc60da36d` on `main`, the merge commit for PR #7. Initial and replacement uploads now verify that amount, currency, and reference evidence comes from a single current payment record. Competing records or unresolved historical context produce `ambiguous_payment_context` and withhold the payment fields and evidence. A clearly identified current record can still pass when history is present. Saved results and replays keep their original values and extractor version. New uploads with a supported current reference still use the existing fee and reference reuse checks.

Development used fresh synthetic receipts for competing records, amount and reference split across records, historical context with and without a clear current payment, and clean receipts. The deterministic path is extractor version 3 and the opt-in path is version 4. Fallback is off by default. M3 remains open.

## Frozen comparison

[The M3.4 report](M3.4-COMPARISON.md) compares all three paths with the [M3.3 snapshot](M3.3-COMPARISON.md) using the original manifest SHA-256 `cbebaf9ab0a992207b6670094d3d6872f584a8622d5b13054cbfe0a83f97fb8f`.

- The two previous false passes, `statement-multiple-records` and `statement-historical-record`, now route to review. All paths have **0/5 false passes**, **0 newly unnecessary reviews**, and **6/8 outcome agreement**. Manual review rises from 5/8 to 7/8. `statement-settled` and `statement-label-value-table` still return review against an expected pass. Finding agreement stays at 1/8.
- The guard triggers on **4/8** PDFs. Each opt-in path makes **3** calls, down from 5. The mock recovers **0** fields. All paths return the same values, evidence, and findings.
- The guard removes seven excerpts. Five were unsupported in context. The guard also withholds the supported INR excerpt from `statement-multiple-records` because it cannot select a single payment. It withholds the supported reference from `statement-eur-payment` because the rules cannot link it to the pipe-delimited amount row. Supported evidence changes from **8/13** emissions to **6/6**. Amount, currency, and reference exact match change from **3/8, 5/8, 3/8** to **4/8, 3/8, 3/8**.

## Local verification

Linux, uv 0.13.9, Python 3.12.14, pypdf 6.21.4, disposable PostgreSQL 17.9, and Chromium 156.0.8078.79. Commands ran from the repository root with `UV_CACHE_DIR=/tmp/docflow-uv-cache`.

| Command | Outcome |
|---|---|
| `uv run --locked python -m evaluation.baseline --output-dir /tmp/docflow-m34-baseline` | Original dataset digest verified and [M3.1 baseline](M3.1-BASELINE.md) reproduced byte for byte. |
| `uv run --locked python -m evaluation.compare_fallback --output-dir /tmp/docflow-m34-previous` | [M3.3 snapshot](M3.3-COMPARISON.md) reproduced byte for byte. |
| `uv run --locked python -m evaluation.compare_fallback --current-payment --output-dir /tmp/docflow-m34-current` | Original digest verified. Repeat runs reproduced the M3.4 report and observations JSON byte for byte. |
| `TEST_DATABASE_URL=postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_test CHROMIUM_EXECUTABLE=/usr/bin/chromium uv run --locked pytest` | 120 passed, 0 skipped, including PostgreSQL and Chromium. |
| `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy`, `uv run --locked mypy src migrations tests evaluation`, and `git diff --check` | Passed. |

The frozen run measures deterministic behavior on eight synthetic text PDFs from one layout and one fee. Record detection depends on recognized labels, headings and separators present in the extracted text. Hosted evaluation remains open.

**Next task** Review the draft PR, including the evidence losses in the frozen comparison.
