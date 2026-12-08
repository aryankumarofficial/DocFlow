# Architecture

## Dependency direction

One FastAPI service uses Postgres. Routes and templates call the application use case. The use case depends on the domain and typed transaction and extraction interfaces. The pure domain checks use fee, receipt, and evidence data. Postgres and PDF parsing live in separate infrastructure adapters.

| Path | Responsibility |
|---|---|
| `src/docflow/main.py` | Application factory and server-selected demo workspace, actor, and provider namespace |
| `src/docflow/staging.py` | Read-only staging factory with the fixed synthetic walkthrough and health routes |
| `src/docflow/web/` | HTTP validation, local reviewer context, API responses, and Jinja pages |
| `src/docflow/application/submissions.py` | Intake, fingerprinting, replay, and saved-read use cases |
| `src/docflow/application/reviews.py` | Workspace-scoped inbox, saved review detail, decisions, and replacement workflow |
| `src/docflow/domain/registration.py` | Fee and receipt values, evidence, and deterministic checks |
| `src/docflow/infrastructure/db/` | Postgres settings, queries, and transaction adapter |
| `src/docflow/infrastructure/extraction/pdf.py` | Bounded PDF text extraction and evidence matching |
| `src/docflow/infrastructure/extraction/current_payment.py` | Deterministic payment-record selection and review findings |
| `src/docflow/infrastructure/extraction/fallback.py` | Opt-in fake provider boundary and candidate verification |
| `migrations/` | Alembic schema and synthetic workspace fee versions |
| `tests/` | Unit, real Postgres integration, and Chromium smoke tests |

## M1 flow and persistence

The request validates multipart shape and limits before the synchronous intake runs in a worker thread. A Postgres transaction inserts a submission claim using the unique `(workspace_id, idempotency_key)` constraint and `ON CONFLICT DO NOTHING`. At READ COMMITTED a concurrent retry waits for the winning claim, then reads the committed result in a new statement. A failed attempt rolls back the intake claim, any payment-reference claim, extraction, and findings. A conflicting fingerprint returns 409. Identical replays bypass fee resolution, PDF extraction, domain checks, and reference claiming.

For a new claim the server selects the highest fee version from `workflow_configs` for the workspace, `training_registration_v1`, event, and category. The extraction adapter reads up to five text pages, observes the PDF parser's resource budgets, and limits extracted text to 50,000 characters per page and each retained excerpt to 160 characters. The domain compares the integer amount only when the receipt currency matches the saved fee currency. Payment date, window, OCR, and external processing are outside the slice.

`submissions` holds the workspace, registration and selection fields, retry metadata, and creation timestamp. `extraction_results` holds the resolved fee snapshot (workflow, version, integer minor amount, and currency), extractor version, extracted values, bounded evidence, and outcome. `check_results` preserves ordered findings and their evidence. Fee changes create a new version and saved results retain their original fee. The raw PDF, filename, and full page text are transient. Only matched evidence excerpts and processing metadata are retained. Saved reads scope the submission by server workspace and attach the saved extraction and findings.

## M2.1 review persistence

The review adapter scopes inbox, position, evidence, and history queries by the server-resolved workspace. Inbox pages use a keyset cursor on the indexed workspace, creation time, and submission ID. Review detail reuses the M1 result loader and reads audit entries only through the revision returned with the current position.

Migration `0003_reviewer_decisions` initializes existing and new submissions at `pending`, revision `0`. A decision locks the scoped submission row, compares the expected revision, and updates the review position and inserts the audit entry in one transaction. A competing request waits for the row lock and compares against the committed revision. Audit rows are keyed by submission and revision. A database trigger blocks updates, deletes, and truncation of review history. Evidence and findings remain in the M1 tables and are read from their saved values.

## M2.2 reference claims

For a new intake with a reference, the application claims `(workspace_id, provider_namespace, reference)` before saving the result. On a conflict, Postgres waits for the competing insert to finish. A second statement at READ COMMITTED checks whether the existing owner's external registration ID matches the current one. The claim and the saved result share the intake transaction. The adapter returns an ownership match without exposing the owner's ID. A mismatch appends the current receipt's reference evidence as a finding.

Migration `0004_payment_reference_claims` backfills the claim table from saved extractions with a reference. It selects the first submission by creation time and ID in each key group and leaves historical results and decisions intact. See the [claim decision](adr/0002-payment-reference-claims.md) for the ownership rule and rollout tradeoff.

## M2.3 replacement persistence

The upload takes the same scoped original-submission row lock as the decision use case. It checks for a replay before comparing the review position, then lets a fresh key proceed only for an unfulfilled current request. The original supplies the registration fields and fee snapshot. The shared receipt checks use the new PDF and the same provider namespace as intake.

Migration `0005_replacement_links` adds a link to the original decision revision and the replacement attempt. A uniqueness constraint allows one replacement per original and revision. Foreign keys bind both attempts to the same workspace and bind the request revision to its audit entry. The attempt, extraction, reference claim, findings, and link commit together. See the [replacement decision](adr/0003-replacement-attempt-links.md).

Review detail loads direct links by workspace alongside the saved result and history. The ordinary saved-read query only serves initial intake attempts. The PDF retention policy applies to replacement PDFs as well.

## M3.2 extraction fallback

Both intake flows use the same `ReceiptChecks`. At composition, an injected fake provider selects the optional extraction path. The extraction boundary returns supported receipt fields and any extraction findings. The application combines those findings with deterministic fee and reference reuse checks before saving the result. See the [fallback contract](AI-EVALUATION.md#m32-optional-extraction-fallback).
