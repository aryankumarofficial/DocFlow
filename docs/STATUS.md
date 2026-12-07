# Current status

**2026-12-07 · M3.3 held-out mock comparison · Local diff review**

Branch `m3.3-fallback-comparison` starts at `07a2ce17ea4e27d61ca11689a72144bbaebabe24`, the merge commit for PR #6 on `main`. The M3.1 report reproduced byte for byte. The comparison verifies the original manifest digest and runs the same eight synthetic billing statements through rules-only, M3.2 with an abstaining provider, and M3.2 with a deterministic text-only provider. [Frozen baseline](M3.1-BASELINE.md) · [Per-case comparison](M3.3-COMPARISON.md)

The context guard triggered on **0/8** cases. The mock made **5 calls** and recovered **0 fields**. All three paths gave identical field values, evidence, outcomes, and reason codes. Amount, currency, and reference exact match stayed at **3/8**, **5/8**, and **3/8**. Of 13 non-null predictions, 4 were incorrect and 8 had evidence that supported the value in context. Manual review stayed at **5/8**, outcome agreement at **4/8**, and finding agreement at **1/8**. No case regressed relative to rules-only.

Both `statement-multiple-records` and `statement-historical-record` still incorrectly pass in every path with zero provider calls. The guard misses the pipe-delimited competing record in the first case and the `Previous period (historical)` heading and pipe-delimited current record in the second. Both retain three populated baseline fields, which bypasses the provider. `statement-settled` and `statement-label-value-table` still route to review even though the labels call for them to pass.

## Local verification

Linux with uv 0.13.9, Python 3.12.14, pypdf 6.21.4, disposable PostgreSQL 17.9, and Chromium 156.0.8078.79. Commands ran from the repository root with `UV_CACHE_DIR=/tmp/docflow-uv-cache`.

| Command | Outcome |
|---|---|
| `uv run --locked python -m evaluation.baseline --output-dir /tmp/docflow-m3.1` and `cmp docs/M3.1-BASELINE.md /tmp/docflow-m3.1/report.md` | Frozen digest verified and baseline report reproduced byte for byte. |
| `uv run --locked python -m evaluation.compare_fallback --output-dir /tmp/docflow-m3.3` | Frozen digest verified. Repeat runs produced byte-identical Markdown and JSON. |
| `uv run --locked pytest tests/unit/test_evaluation.py tests/unit/test_fallback_comparison.py tests/unit/test_extraction_fallback.py` | 43 passed, 0 skipped. |
| `TEST_DATABASE_URL=postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_test CHROMIUM_EXECUTABLE=/usr/bin/chromium uv run --locked pytest` | 103 passed, 0 skipped, including PostgreSQL and Chromium. |
| `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy`, `uv run --locked mypy src migrations tests evaluation`, and `git diff --check` | Passed. |

The mock comparison measures adapter calls, guard coverage, accepted evidence, and deterministic checks on eight PDFs from one frozen synthetic text layout and one fixed fee. The mock uses the application's alternate label grammar and the text sent to the adapter. Its results cannot establish hosted-model accuracy, generalization, safety, latency, or cost. OCR, cross-submission reuse, persistence, and human review are outside the comparison. Production fallback remains off by default, hosted CI has not run for this local diff, and M3 remains open.

**Next task** After local diff review, design and test context handling for competing and historical records using new development fixtures, then rerun the frozen comparison.
