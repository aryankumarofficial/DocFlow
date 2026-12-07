# Runbook (activate during implementation)

## Local development
M1 must replace this paragraph with tested setup for Windows and Linux, including Python/runner version, dependency sync, local Postgres (Docker or documented existing instance), env example, migrations, demo seed, app startup URL, and exact test commands. Keep development/test databases separate. Document how to verify the DB target before any reset. Do not add placeholder commands users might mistake for tested setup.

## Deploy (M4)
Target one Render web service and managed Postgres such as Neon. Use runtime env vars for database and optional model; require startup config validation and a private/synthetic mode toggle. Set a liveness check with no dependency calls and a readiness check with a bounded DB check and no credentials in output. Run migrations deliberately once before switching traffic, record deployed revision, and verify upload/result flow with synthetic fixtures. Check cold start, free-tier behavior, and reviewer isolation before sharing. Render local disk is not persistent; use Postgres for results and private object storage only if needed.

## Troubleshooting and rollback
Capture request ID and category, not raw evidence. If startup fails, check env, migration history, and readiness before retrying. If extraction fails, reach the known synthetic fixture and compare adapter/version; degrade to manual review. Revert application revision only when schema is compatible. Let unsafe schema rollback use a reviewed forward migration or tested restore plan. Document release-specific checks in the PR/release note.
