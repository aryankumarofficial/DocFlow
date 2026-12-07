# Roadmap

- [ ] **M1 — deterministic vertical slice (active).** Upload small synthetic text PDFs, extract and show evidence, compare with trusted seed config and save results; API read/intake, safe retries, migrations, tests, and basic CI. Required fixtures: match, mismatch, missing field, malformed upload. Read [architecture](ARCHITECTURE.md), [API](API.md), [UI](UI.md), [delivery](DELIVERY.md), and the [first task](../CODEX-FIRST-TASK.md).
- [ ] **M2 — reviewer workflow.** Inbox, decisions with audit history, cross-registration duplicate flag and race test, replacement flow, visibility/access verification. Include a demo from upload to decision.
- [ ] **M3 — evidence-backed AI evaluation.** Optional hosted extraction fallback, bounded inputs and provider failures, evaluation report comparing baseline and fallback on held-out layouts. Enable fallback for the demo only if evidence supports it.
- [ ] **M4 — placement release.** Synthetic public demo; deployment and rollback documentation; verify cold-start path, accessibility, smoke cases and isolation; short demo recording and README screenshots.
- [ ] **Later, only on demand.** Policy citations through RAG, one authenticated website integration, then a second document workflow to validate reusable configuration.

A milestone closes only when acceptance is verified or a nonessential item is explicitly deferred. Link evidence in STATUS, update this checklist in the same PR, and name the next task. No code or deployment has been shipped by this starter.
