# Current status

**2026-12-08 · M3 complete for the deterministic DocFlow V1 demo**

Tested clean `main` at `465282a845ab1ef335543b6cd7fb3eaa2a43c30f` after PR #10. Default deterministic extractor version 5 ran through `POST /v1/submissions` with fallback disabled on disposable PostgreSQL 17.9. The server supplied the Training Demo Standard fee of INR 499.00. Hosted fallback and live-provider evaluation are explicitly deferred. Fallback stays disabled for V1.

## Fresh synthetic release set

Before extraction, six text-layer PDFs were hashed and paired with expected fields, page excerpts, outcomes and finding codes. The repository contains the [frozen labels and PDFs, scored observations, and reproduction instructions](../evaluation/v1_release/README.md).

| Case | Expected and observed | Selected payment and source evidence |
|---|---|---|
| `portal-v1-clean` | Pass | INR 499.00, `V1-PORT-482`. Page 1 has `Amount paid: INR 499.00` and `Payment reference: V1-PORT-482`. |
| `counterfoil-v1-currency` | Needs review · `currency_mismatch` | USD 499.00, `V1-FX-587`. Page 1 has `Amount paid: 499.00`, `Currency: USD` and `Payment reference: V1-FX-587`. |
| `counterfoil-v1-current-with-history` | Pass | INR 499.00, `008591`. Page 1 current stub has `Funds received [INR 499.00]` and `Trace number [008591]`. |
| `advice-v1-current-with-history` | Pass | INR 499.00, `V1-REM-083C`. Page 2 current item has `Applied funds [INR 499.00]` and `Settlement trace [V1-REM-083C]` on one line. |
| `advice-v1-short-with-superseded-copy` | Needs review · `amount_mismatch` | INR 425.50, `V1-REM-086D`. Page 2 applied item has `Applied funds [INR 425.50]` and `Settlement trace [V1-REM-086D]`. Page 1 has the superseded INR 499.00 copy. |
| `advice-v1-two-candidates` | Needs review · `ambiguous_payment_context` and three `missing_field` findings | Both entries are candidates. Amount, currency and reference are null and evidence is empty. |

All six API results matched the labels, and all six saved reads matched the upload responses. **Three automatic passes, three required reviews, zero failed cases, zero false passes and zero unnecessary reviews.** All 9/9 automatic-pass field excerpts and 15/15 emitted field excerpts appeared on their cited pages and supported the labeled payment.

The existing browser and reviewer integration checks passed on Chromium 156 and PostgreSQL 17.9. Ran `uv run --locked pytest -q tests/e2e/test_upload.py tests/integration/test_reviews.py` with `TEST_DATABASE_URL` set to the disposable database and `CHROMIUM_EXECUTABLE=/usr/bin/chromium`. **27 passed, zero skipped.** Browser coverage includes lost-response retry, audited reviewer decisions, reused references and linked replacement upload and review.

The demo supports the tested text-layer portal, cashier counterfoil and remittance-advice forms. The release check covers six synthetic receipts, one fee and the tested labels and headings. Billing statements, scanned PDFs and arbitrary layouts are outside the demo scope. The frozen billing statements still have two unnecessary reviews among three expected passes, for a pipe-delimited payment and a split label-value table.

## M4 checklist

Next task: finalize the synthetic demo samples using the verified layouts.

- [ ] Finalize synthetic-only demo samples and show a clean pass, mismatch, ambiguous payment, reference reuse, safe retry and reviewer/replacement history.
- [ ] Prepare Render and managed Postgres configuration, startup validation, liveness/readiness, deliberate migrations and a schema-compatible rollback or restore procedure.
- [ ] Verify cold start, keyboard accessibility, synthetic smoke at the deployed entry point and reviewer/workspace isolation. Check for secrets and real receipt data before sharing.
- [ ] Record the release revision and verification evidence. Capture a short demo recording and README screenshots.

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

## M3.6 reproduction and verification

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
