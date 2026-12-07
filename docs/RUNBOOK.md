# Runbook

## Local development

Install Docker and [uv 0.13.9](https://docs.astral.sh/uv/getting-started/installation/). Run the commands from the repository root. `.python-version` pins Python 3.12.14 and `uv.lock` locks runtime and development dependencies.

```sh
uv --version
uv python install
uv sync --locked
docker run --rm -d --name docflow-m1-postgres -e POSTGRES_USER=docflow -e POSTGRES_PASSWORD=docflow -e POSTGRES_DB=docflow_dev -p 127.0.0.1:55432:5432 postgres:17.9-alpine
docker exec docflow-m1-postgres pg_isready -U docflow -d docflow_dev
docker exec docflow-m1-postgres createdb -U docflow docflow_test
```

Run `pg_isready` again if Postgres is starting. This container is disposable and binds to localhost. An existing development Postgres instance also works with dedicated development and test databases and a test user with `CREATEDB`. The test fixture creates a unique database, checks migration upgrade, downgrade, and re-upgrade, and drops only that generated database. Always verify the host and database before running any migration or database reset.

For Bash, export the settings from [.env.example](../.env.example):

```sh
export DATABASE_URL=postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_dev
export TEST_DATABASE_URL=postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_test
```

For PowerShell, set the same values in the process environment:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_dev"
$env:TEST_DATABASE_URL = "postgresql+psycopg://docflow:docflow@127.0.0.1:55432/docflow_test"
```

For an existing local database, stop intake before upgrading to `0004_payment_reference_claims` and restart with the updated application after the migration. This lets the backfill see all committed submissions before new intake uses the claim table. Downgrading below this migration drops the claim table and keeps saved results.

Run the following in either shell:

```sh
docker exec docflow-m1-postgres psql -U docflow -d docflow_dev -Atc "SELECT current_database()"
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked uvicorn --factory docflow.main:create_app --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/`. Choose Training Demo and Standard, enter a synthetic registration ID, and upload either sample from the form. The sample match uses INR 499.00 and reference `000123`. The migration seeds these version-1 fees for `training_registration_v1` in the `demo` workspace:

| Event ID | Ticket category | Expected fee |
|---|---|---|
| `training-demo` | `standard` | INR 499.00 |
| `training-demo` | `student` | INR 299.00 |
| `training-advanced` | `standard` | INR 799.00 |

## Local reviewer desk

Apply the migrations to a disposable synthetic database. Set `DOCFLOW_LOCAL_REVIEW_PASSWORD` to a strong ASCII password in the server process environment to enable review. With Bash, start a direct loopback listener as follows:

```sh
read -rs -p "Local reviewer password: " DOCFLOW_LOCAL_REVIEW_PASSWORD
printf '\n'
export DOCFLOW_LOCAL_REVIEW_PASSWORD
uv run --locked uvicorn --factory docflow.main:create_app --host 127.0.0.1 --port 3000 --no-proxy-headers
```

Open `http://127.0.0.1:3000/review` and use the username `demo-reviewer` with that password. Keep the reviewer listener on loopback for direct access from the same machine. The demo setting grants one fixed reviewer account in the `demo` workspace. Leave the password unset for intake-only mode. Downgrading below `0003_reviewer_decisions` removes review state and audit history from the database.

To demonstrate a replacement, submit the synthetic mismatch sample, open it in the reviewer inbox, and save Request replacement with a note. Upload the matching sample from the original detail. Approve the new attempt and use Linked attempts to see the original result and request. Reopen the new attempt from the original's replacement link.

Apply `0005_replacement_links` before starting the M2.3 app. Existing replacement requests can be fulfilled after upgrading. A downgrade below that revision removes the links and keeps the attempts and decisions. Use a pre-upgrade backup or a fresh disposable synthetic database if reverting the app, since older versions treat saved replacement attempts as ordinary intake records.

## Verification

Install Chromium using the locked Playwright version. On a Linux runner that also needs browser system libraries, use `uv run --locked playwright install --with-deps chromium`.

```sh
uv run --locked playwright install chromium
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
```

Set `CHROMIUM_EXECUTABLE` to use a compatible existing Chromium. Keep `TEST_DATABASE_URL` set to run the Postgres and browser tests. With no test DSN those tests are explicitly skipped. Stop the disposable database with `docker stop docflow-m1-postgres` after finishing. Docker removes the container and its local data.

## Deploy (M4)
Target one Render web service and managed Postgres such as Neon. Use runtime env vars for database and optional model; require startup config validation and a private/synthetic mode toggle. Set a liveness check with no dependency calls and a readiness check with a bounded DB check and no credentials in output. Run migrations deliberately once before switching traffic, record deployed revision, and verify upload/result flow with synthetic fixtures. Check cold start, free-tier behavior, and reviewer isolation before sharing. Render local disk is not persistent; use Postgres for results and private object storage only if needed.

## Troubleshooting and rollback
Capture request ID and category, not raw evidence. If startup fails, check env, migration history, and readiness before retrying. If extraction fails, reach the known synthetic fixture and compare adapter/version; degrade to manual review. Revert application revision only when schema is compatible. Let unsafe schema rollback use a reviewed forward migration or tested restore plan. Document release-specific checks in the PR/release note.
