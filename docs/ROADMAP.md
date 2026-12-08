# Roadmap

- [x] **M1 — deterministic vertical slice.** Verified locally with seeded Postgres fees, saved snapshots, amount/currency/reference extraction, image-only handling, API intake/read, concurrent replay, and a browser retry after a lost response. Includes migrations, locked local setup, and CI configuration. Payment dates and windows are deferred and `paid_on` remains null. See [verification](STATUS.md), [API](API.md), and [runbook](RUNBOOK.md).
- [x] **M2 — reviewer workflow.** Verified locally with the inbox, decisions and audit history, cross-registration duplicate flag and race test, replacement flow, access and visibility checks, and browser coverage from upload to decision. See [verification](STATUS.md).
  - [x] **M2.1** Local workspace-scoped inbox and saved evidence detail, audited decisions, access and concurrency checks, and an upload-to-decision browser test. See [verification](STATUS.md).
  - [x] **M2.2** Cross-registration reference reuse within a workspace and provider namespace, verified with a Postgres race and reviewer-desk browser test.
  - [x] **M2.3** Local replacement uploads create linked pending attempts with the original fee snapshot. Verified with Postgres access, audit, replay, and concurrency checks and a browser test from request through replacement review.
- [x] **M3 — deterministic V1 demo.** The [release check](STATUS.md#fresh-synthetic-release-set) validates the tested text-layer portal, cashier counterfoil and remittance-advice forms. Billing statements, scanned PDFs and arbitrary layouts are outside scope. Fallback stays disabled. Hosted fallback and live-provider evaluation are explicitly deferred.
  - [x] **M3.1** Frozen synthetic receipt dataset split by layout family and an unchanged deterministic extraction [baseline](M3.1-BASELINE.md).
  - [x] **M3.2** Off-by-default extraction fallback with a fake provider, evidence checks, and deterministic review routing for conflicts, historical context, and adapter failures. See [fallback contract](AI-EVALUATION.md#m32-optional-extraction-fallback).
  - [x] **M3.3** Frozen held-out [mock comparison](M3.3-COMPARISON.md) with guard and provider effects measured separately. Both baseline false passes persist.
  - [x] **M3.4** Current-payment review routing for initial and replacement uploads, with fresh development fixtures and a [frozen comparison](M3.4-COMPARISON.md).
  - [x] **M3.5** Evaluate the unchanged deterministic guard on [two new frozen layouts](M3.5-GUARD-VALIDATION.md) and rerun the original statement regression.
  - [x] **M3.6** Improve current-payment selection and [score both frozen sets](STATUS.md#frozen-regressions).
- [ ] **M4 — placement release.** Synthetic public demo; deployment and rollback documentation; verify cold-start path, accessibility, smoke cases and isolation; short demo recording and README screenshots.
  - [x] **M4.1** Prepare the synthetic walkthrough and staging configuration. Rehearse startup, smoke and restore on disposable Postgres. See [local verification](STATUS.md#m41-local-verification).
  - [ ] Verify hosted startup, demo accessibility and isolation, and capture release materials.
- [ ] **Later, only on demand.** Policy citations through RAG, one authenticated website integration, then a second document workflow to validate reusable configuration.

A milestone closes only when acceptance is verified or a nonessential item is explicitly deferred. Link evidence in STATUS, update this checklist in the same PR, and name the next task.
