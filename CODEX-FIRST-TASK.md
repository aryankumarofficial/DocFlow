# First Codex task: M1 vertical slice

Read AGENTS.md, docs/INDEX.md, docs/STATUS.md, and the M1 links in docs/ROADMAP.md. Inspect Git status and identify preexisting changes. Implement **only M1** of DocFlow, then stop for review.

Build one working slice: upload a small synthetic text receipt PDF using a simple FastAPI page; extract amount, currency, payment reference, and date with rules; look up the fee and payment window in a seeded Postgres workflow; compare values; persist the submission and check results; show them in one result view with evidence. Implement the M1 API endpoints and migrations. Add a reproducible local run path and CI for lint/types/tests as scoped in DELIVERY. Scope all writes to the seeded workspace.

Test at least: match, wrong amount, missing field, a malformed/non-PDF input, and isolation of fee lookup from submitted data. For the same idempotency key, demonstrate safe replay and rejection on changed input. Use fixtures only. If a Postgres integration check can't run, say why; don't silently substitute SQLite for claims about Postgres.

Do not add AI, RAG, OCR, payment verification, external integrations, auth platforms, cloud deployment, or the M2 reviewer inbox. Keep the code boundaries aligned with Architecture; don't introduce a separate service or worker. Read only targeted sections/files but verify against changed code and tests. Update STATUS, ROADMAP, and any affected docs in the same diff. End with test commands/results, unresolved risks, and one next action. Do not merge or deploy.
