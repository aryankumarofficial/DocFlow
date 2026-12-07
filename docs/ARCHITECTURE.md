# Architecture

## Dependency direction
One deployable FastAPI service and Postgres. HTTP/UI calls application use cases; use cases depend on domain data and adapter interfaces; infrastructure implements the interfaces. Domain rules don't import web, SQLAlchemy, I/O, or LLM SDKs. Handler responsibilities: validate shape, call use case, map response. Keep SQL and provider details in infrastructure. Prefer one type and one module per real responsibility.

## Proposed file map (create incrementally)
| Path | Owns |
|---|---|
| src/docflow/main.py | Application factory and wiring |
| src/docflow/web/ | Routes, request/response schemas, templates, response mapping |
| src/docflow/application/ | Analyze/review use cases and ports |
| src/docflow/domain/ | Money, findings, state transitions, deterministic rules |
| src/docflow/infrastructure/db/ | ORM mappings, repositories, transactions |
| src/docflow/infrastructure/extraction/ | Text/PDF adapter, rule extractor, optional LLM adapter |
| migrations/ | Alembic revisions and immutable seed/version strategy |
| tests/{unit,integration,e2e}/ | Rules, DB/API, entry-point workflows |
| tests/fixtures/synthetic/ | Generated examples and documented expected labels |

Use Python, FastAPI + Jinja, Pydantic at boundaries, SQLAlchemy + Alembic, pytest, Ruff, and mypy. Choose and pin a supported Python minor and lock dependencies during M1. Use one runner and consistent commands; keep a boring HTML UI rather than splitting frontend/backend deployment. Don't create empty layers before they're needed.

## Flow and persistence
Validate upload → resolve immutable config snapshot → extract page text → normalize typed fields + evidence → run pure checks → store result → display/review. M1 processes bounded text PDFs synchronously with explicit limits; M3 model fallback uses a hard deadline and produces a review finding on failure. Add a durable queue only when longer tasks require it. No third-party API calls inside a DB transaction.

Tables: workflow_configs (version, event, ticket category, amount/currency, window); submissions (workspace, external registration, config snapshot, processing and review state, idempotency metadata); extraction_results (version, normalized fields, minimized evidence); check_results (codes and evidence links); review_actions (actor, timestamp, reason; M2). Store monetary values as integer minor units. Use Postgres constraints and transactions for idempotency, isolated lookups, and reference claims; for concurrent uploads, use an atomic claim (unique scoped key), keep both submissions, and flag the second one rather than losing it. Restrict reference comparison to the same workspace and provider namespace; document the synthetic pilot namespace. Keep replacement attempts linked to the same registration. Never duplicate or erase historical review actions.

Set UTC timestamps consistently; payment-date-only checks use the event's configured calendar zone. Use versioned fee snapshots so a later settings edit does not change previously evaluated cases. Document any additions here before saying they exist.
