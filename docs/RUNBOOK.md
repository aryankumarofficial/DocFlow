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

## Render and managed Postgres

The [Blueprint](../render.yaml) uses a single Render web service with manual deploys and a
pre-deploy command. The Starter plan is selected for pre-deploy command support. Use a
dedicated Neon staging database with a direct endpoint and a dedicated role that owns the
staging schema. [The setting template](../.env.staging.example) specifies the psycopg driver,
TLS verification, and placeholders. Store the real DSN in Render's secret setting.

`docflow.staging:create_app` binds to the Render port and requires
`DOCFLOW_MODE=synthetic-read-only`. Leave `DOCFLOW_LOCAL_REVIEW_PASSWORD` absent. Only the
synthetic walkthrough at `/` and the two health endpoints are served. Keep private
[uploads and reviewer walkthrough](PLACEMENT-DEMO.md#private-walkthrough) on direct loopback
with a separate disposable database. Never route or tunnel the loopback desk through an
HTTP proxy.

### Startup, migration and seed

Confirm the intended database and role before any migration. On an existing staging database,
take a backup first using the procedure below. Render runs these commands from the repository
root in this order:

```sh
pip install uv==0.13.9
uv sync --locked --no-dev
uv run --locked --no-dev alembic upgrade head
uv run --locked --no-dev uvicorn --factory docflow.staging:create_app --host 0.0.0.0 --port "$PORT"
```

`0002_seed_training_fees` seeds the demo workspace and the three fee configurations listed
above. A fresh database uses `upgrade head` for both migration and seed. Run migrations once
per release through the Blueprint pre-deploy command. Use `uv run --locked --no-dev alembic current`
to confirm `0005_replacement_links (head)`. Leave the staging access path on the previous revision
if migration fails. Inspect the database revision and logs before retrying.

`GET /healthz` reports process liveness without database access. Render's `GET /readyz`
checks the expected Alembic revision and active Training Demo Standard seed. It returns only
`{"status":"ready"}` (200) or `{"status":"unavailable"}` (503). Requests have an application
deadline and Postgres connection and statement timeouts. The walkthrough is fixed synthetic
content and can still render during an outage.

### Local staging smoke

With the disposable Docker Postgres from [local development](#local-development), run the
same startup on loopback using its development DSN and a distinct port.

```sh
export DOCFLOW_MODE=synthetic-read-only
unset DOCFLOW_LOCAL_REVIEW_PASSWORD
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn --factory docflow.staging:create_app --host 127.0.0.1 --port 13000
```

In a second shell, check the response bodies and status codes:

```sh
demo_base=http://127.0.0.1:13000
curl -fsS "$demo_base/healthz"
curl -fsS "$demo_base/readyz"
curl -fsS "$demo_base/" | grep -F 'Checks passed'
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$demo_base/"  # 405
for path in /review /v1/submissions /v1/submissions/synthetic/review /v1/submissions/synthetic/replacements; do
  curl -sS -o /dev/null -w '%{http_code}\n' "$demo_base$path"           # 404
  curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$demo_base$path"   # 404
done
```

To rehearse a missing schema, start the staging process against a fresh disposable database
before migrating. Expect liveness 200 and readiness 503, then readiness 200 after migration.
For a disposable database outage, use its maintenance database to disallow connections,
verify liveness stays 200 and readiness returns 503, and re-enable connections or restore
into a fresh database and restart. Unset `DOCFLOW_MODE` when returning to the private app.

### Rollback or restore

Record the running application revision, `alembic current`, the database identity and the
backup location before a release. If a bad release leaves a compatible schema, use Render
rollback to the last known good **read-only staging** deploy. Confirm compatibility with that
revision's expected schema and run the health and route smoke again. The PR #11 base predates
the read-only staging entry point. On the first staging release, suspend the service if
rollback is needed and use the restore procedure.

For an incompatible schema or suspected corruption, suspend the staging service while
recovering. Export a pre-release custom-format dump using a PostgreSQL client matching the
server major version. Keep the dump in private storage. Use a fresh database for restore.
Set `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, `PGSSLMODE=verify-full`, and a trust root
such as `PGSSLROOTCERT=system` with a supporting client. Supply credentials through the
client's password prompt or private password file. Verify source and target before each step:

```sh
# PGDATABASE points at the existing dedicated staging database.
psql -X -v ON_ERROR_STOP=1 -Atc 'SELECT current_database(), current_user'
(umask 077 && pg_dump --format=custom --no-owner --no-privileges -f docflow-staging.dump)

# Provision a fresh managed database and set PGDATABASE and the other PG settings
# to that target before running restore.
psql -X -v ON_ERROR_STOP=1 -Atc 'SELECT current_database(), current_user'
pg_restore --no-owner --no-privileges --exit-on-error --single-transaction \
  --dbname="$PGDATABASE" docflow-staging.dump
psql -X -v ON_ERROR_STOP=1 -Atc 'SELECT version_num FROM alembic_version'
```

Validate the restored copy using the staging factory from a compatible read-only revision.
Update Render's `DATABASE_URL` only after validating the target, then resume with the compatible
revision and repeat health and route smoke. Confirm the saved synthetic result on a private
test copy if the backup contains submissions. Retain the previous database until recovery is
accepted. If there is no usable backup and the environment is entirely synthetic, build a
new dedicated empty database using the compatible revision's migrations and seed. Keep
in-place destructive downgrades out of the staging recovery path.

### Troubleshooting

Check env settings, the migration revision, and readiness before retrying startup. Capture
a request ID and category in incident notes. Keep DSNs and raw evidence out of logs and notes.
For local extraction issues, compare the deterministic version and known synthetic fixture.
