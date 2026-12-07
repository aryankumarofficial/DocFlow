# Current status

**2026-12-08 · M3.5 deterministic guard validation · Draft PR review**

Branch `m3.5-layout-validation` starts at `a15bf3b6ef82ada868f2379ce74e07d9f22e5c43` on `main`, the merge commit for PR #8. M3 remains open. M3.5 froze eight new synthetic PDFs and their current-payment labels, page excerpts, and review outcomes before the first extraction run. The evaluation used default extractor version 3 with fallback disabled.

## Results

The [per-layout report](M3.5-GUARD-VALIDATION.md) gives the denominators, field results, and outcomes. The new layouts produced **2/4 false passes**, **1/4 unnecessary reviews**, and field exact match of **5/8 amount, 6/8 currency, and 5/8 reference**. All 18 emitted excerpts appeared on their stated pages and **12/18** supported the current-payment field in context.

- **Cashier counterfoils** had 0/2 false passes and 1/2 unnecessary reviews. The guard rejected the split stubs and the EUR case went to review for a currency mismatch. The archived and current sections were explicit in `counterfoil-with-archive`, but the current stub's bracketed labels yielded no recognized payment block. The guard withheld all three fields.
- **Remittance advice** had 2/2 false passes and 0/2 unnecessary reviews. `advice-competing-items` passed on the first candidate because the second used different labels. `advice-short-with-file-copy` passed on a superseded INR 499.00 file copy while the applied item showed INR 349.00. In that case the currency matched by value, but the excerpt still came from the superseded record.
- **Billing statement regression** matched every recorded M3.4 rules-only observation, including 0/5 false passes, 2/3 unnecessary reviews, and 6/6 supported field emissions.

## Reproduction and verification

From the repository root:

```sh
uv run --locked python -m evaluation.validate_guard --output-dir /tmp/docflow-m3.5
```

The runner verifies both frozen manifests and produces the eight new PDFs, `labels.json`, `observations.json`, and `report.md`. Two runs produced identical files. The original fixtures and reports are unchanged. The M3.1, M3.3, and M3.4 commands reproduced all three prior reports byte for byte.

`TEST_DATABASE_URL=postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_test CHROMIUM_EXECUTABLE=/usr/bin/chromium uv run --locked pytest` passed all 122 tests with zero skips on disposable PostgreSQL 17.9 and Chromium 156. Ruff lint and format, `uv run --locked mypy`, `uv run --locked mypy src migrations tests evaluation`, and `git diff --check` passed.

The new sample contains four cases per layout, one fee, and synthetic text layers. Exact field matches include nulls. The evaluation measures independent submissions, with application tests covering reference reuse and saved attempts.

**Hosted comparison recommendation** Defer a hosted comparison of the current fallback. A local opt-in mock check made zero provider calls on all three outcome failures. Both false passes already had evidence for all three fields, and the unnecessary review returned a guard finding before fallback could run. Revisit a hosted comparison after addressing current-payment selection.

**Next fix** Improve current-payment selection using fresh development fixtures for competing entries, superseded records, and explicit current sections with unfamiliar labels. Keep the frozen M3.5 cases for regression scoring.
