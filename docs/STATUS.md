# Current status

**2026-12-08 · M3.6 current-payment selection · Draft PR review**

Branch `m3.6-current-payment-selection` starts at `8867cfb83d4232e7c96ff430d6bbc468937bada7` on `main`, the merge commit for PR #9. M3 remains open. The default extractor is version 5. The opt-in extractor is version 6 and fallback remains off by default.

Initial and replacement uploads now count headed competing entries even when those entries have unfamiliar or missing fields. The selector recognizes superseded copies and scopes extraction to one unambiguous current record. Explicitly current or applied entries can supply supported bracketed amount and trace lines with original page evidence. Unresolved selections produce `ambiguous_payment_context` with empty fields and evidence and leave their references unclaimed. Both upload paths verify that an incomplete competitor returns no fields and leaves its reference unclaimed. They also verify that a current INR 349.00 payment with a superseded INR 499.00 copy produces `amount_mismatch`, with the current reference saved and subject to reuse checks. Saved reads and replays return the original results.

## Frozen regressions

| Frozen cohort | False passes before → after | Unnecessary reviews before → after | Supported evidence before → after |
|---|---:|---:|---:|
| M3.5 remittance advice | 2/2 → 0/2 | 0/2 → 0/2 | 6/12 → 9/9 |
| M3.5 cashier counterfoil | 0/2 → 0/2 | 1/2 → 0/2 | 6/6 → 9/9 |
| M3.4 billing statements | 0/5 → 0/5 | 2/3 → 2/3 | 6/6 → 6/6 |

- `advice-competing-items` goes to review for ambiguous context with all three fields withheld.
- `advice-short-with-file-copy` goes to review for `amount_mismatch`. The selected page 2 entry reports INR 349.00 and reference `Rem-0959`. The superseded copy showed INR 499.00.
- `counterfoil-with-archive` passes using the current stub's INR 499.00 and reference `000952`.
- Across the eight M3.5 PDFs, amount, currency and reference each matched 8/8 frozen labels. All 18 emitted excerpts appeared on their stated pages and supported the current-payment fields. No previously supported evidence was lost. Six unsupported emissions were dropped or replaced, including the matching currency from the superseded file copy.
- All eight billing statement observations matched M3.4, including field values, evidence, and findings. A separate local opt-in check also matched the original abstaining and mock billing observations and provider-call counts. The local mock received zero calls on the eight M3.5 PDFs.

## Reproduction and verification

From the repository root:

```sh
uv run --locked python -m evaluation.validate_guard --m3.6 --output-dir /tmp/docflow-m3.6
TEST_DATABASE_URL=postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_test CHROMIUM_EXECUTABLE=/usr/bin/chromium uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked mypy src migrations tests evaluation
git diff --check
```

All 137 tests passed with zero skips on disposable PostgreSQL 17.9 and Chromium 156. Ruff lint and format, both mypy checks, and `git diff --check` passed.

The regression runner verifies both frozen manifest digests and writes the PDFs, labels, observations and a Markdown report. The M3.1, M3.3, M3.4 and M3.5 reports reproduced byte for byte.

The sample covers 16 synthetic text-layer PDFs with one INR fee. The explicit heading and bracket grammars cover a limited set of layouts. Two expected passes in the billing statements still go to review, including a pipe-delimited payment and a split label-value table. OCR, arbitrary layouts, and hosted-provider behavior remain unmeasured. Hosted evaluation is deferred.

**Next step** Review the draft PR and its verification results.
