# First Codex task — M1 vertical slice

Read AGENTS.md, docs/INDEX.md, docs/STATUS.md, and the M1 links in docs/ROADMAP.md. Inspect Git status and identify preexisting changes. Implement **only M1** of DocFlow, then stop for review.

Build one working slice. Upload a small synthetic receipt PDF in FastAPI, extract amount, receipt currency, and payment reference with deterministic rules, resolve the versioned fee from the seeded Postgres workspace, save the result with its fee snapshot and evidence, and show the saved result. Keep `paid_on` null. Payment dates and payment windows are deferred beyond M1. Implement the M1 API, migrations, locked local setup, and CI. Scope all writes to the server-selected demo workspace.

Verify match, amount mismatch, missing amount, missing reference, malformed and unsupported inputs, upload limits, and a valid image-only PDF that yields `needs_review` with `unreadable_document`. Check trusted fee selection, immutable snapshots, saved reads, identical and conflicting replays, and concurrent replays on real disposable Postgres. Use a browser smoke test to discard a committed response, retry with the same key, and verify the original submission ID.

Use synthetic fixtures only. Keep LLMs, RAG, OCR, cross-registration reference reuse, review inbox and decisions, payment reconciliation, and deployment outside M1. Update STATUS, ROADMAP, and the affected contracts and runbook in the same diff. Report exact check results and any skipped checks. Leave M1 open if a required check has yet to pass locally or in CI. Stop for review without merging or deploying.
