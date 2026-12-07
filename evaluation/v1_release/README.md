# DocFlow deterministic V1 release evidence

The six included PDFs are synthetic. The labels and PDF hashes were frozen before the first extraction run on main at `465282a845ab1ef335543b6cd7fb3eaa2a43c30f` after PR #10. The [manifest](labels.json) records the server fee, expected fields and page excerpts, result, and finding codes for each PDF. Its SHA-256 is `c1e34aa1af89a2cd6e094a2a40dc5403d5ababdd7aceba8b953ca0178c1db715`. The [scored observations](observations.json) record the actual API output and evidence checks.

The demo supports these tested text-layer portal, cashier counterfoil, and remittance-advice layouts. Billing statements, scanned PDFs, and arbitrary layouts are outside scope. Fallback is disabled. Hosted fallback and live-provider evaluation are deferred.

## Reproduce

Use the locked dependencies and a disposable PostgreSQL database from the [runbook](../../docs/RUNBOOK.md#local-development). From the repository root, set `TEST_DATABASE_URL` to the disposable database and `CHROMIUM_EXECUTABLE` to your installed Chromium. Use a new output path for each run.

```sh
uv sync --locked
uv run --locked python -m evaluation.validate_v1_release --output /tmp/docflow-v1-observations.json
cmp evaluation/v1_release/observations.json /tmp/docflow-v1-observations.json
uv run --locked pytest -q tests/e2e/test_upload.py tests/integration/test_reviews.py
```

The runner verifies the manifest and PDF hashes before upload. It migrates a temporary database and uses default app construction, which selects deterministic extractor version 5 with fallback disabled. It checks upload outcomes, the trusted fee, fields, findings, saved reads, and field evidence. An excerpt must appear on the reported page and contain the pre-labeled excerpt for that field. This allows a full current-payment line to support multiple fields. The command exits unsuccessfully if any case disagrees with its labels or the recorded observations.

Expect three passes, three required reviews, zero false passes, and evidence for all nine fields across the automatic passes. The reviewer and replacement smoke run returned 27 passed with zero skips on PostgreSQL 17.9 and Chromium 156. See the [case results](../../docs/STATUS.md#fresh-synthetic-release-set).
