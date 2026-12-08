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

Use one Render Free web service and a dedicated Neon Free staging database. The
[Blueprint](../render.yaml) specifies the Free plan, manual deploys and the readiness path.
Render installs locked runtime dependencies at build time and starts the read-only app.
The operator runs migrations from a local shell before deployment.

`docflow.staging:create_app` binds to the Render port and requires
`DOCFLOW_MODE=synthetic-read-only`. Leave `DOCFLOW_LOCAL_REVIEW_PASSWORD` absent. Only the
synthetic walkthrough at `/` and the two health endpoints are served. Keep private
[uploads and reviewer walkthrough](PLACEMENT-DEMO.md#private-walkthrough) on direct loopback
with a separate disposable database. Never route or tunnel the loopback desk through an
HTTP proxy.

### Prepare Neon Free locally

1. After staging is authorized, create a dedicated database and schema-owning role in a Neon
   Free project. Record the direct host, database name and role. Select the direct endpoint in
   Neon's connection dialog.
2. Verify the target with a PostgreSQL client. In a private shell set `PGHOST`, `PGPORT`,
   `PGDATABASE`, `PGUSER`, `PGSSLMODE=verify-full` and `PGSSLROOTCERT=system` with a
   supporting client. Run the following and check the returned database and role against Neon.
   Supply the password at the client prompt. Take a private backup first for an existing
   staging database.

   ```sh
   psql -X -W -v ON_ERROR_STOP=1 -Atc 'SELECT current_database(), current_user'
   ```

3. In a private Bash session with shell tracing off, enter the same direct, TLS-verified
   connection string using the [placeholder format](../.env.staging.example). This reads
   the value without echoing it or putting it on the command line or in shell history.
   Keep the connection string out of files, terminal output and PR notes. From the reviewed
   checkout, run:

   ```bash
   read -rs -p 'Neon Free direct DATABASE_URL: ' DATABASE_URL
   printf '\n'
   export DATABASE_URL
   uv run --locked alembic upgrade head
   uv run --locked alembic current
   unset DATABASE_URL
   ```

4. Confirm `0005_replacement_links (head)`. Reconnect to the verified target with the same
   PostgreSQL client settings and check the synthetic fee seed. Expect the three combinations
   and amounts in the [fee table](#local-development), all in INR at version 1. If a command
   fails or the seed differs, stop before deploying and inspect the target and migration state.

   ```sh
   psql -X -W -v ON_ERROR_STOP=1 -c "
     SELECT event_id, ticket_category, version, amount_minor, currency
     FROM workflow_configs
     WHERE workspace_id = 'demo' AND workflow = 'training_registration_v1'
     ORDER BY event_id, ticket_category, version"
   ```

### Deploy manually on Render Free

After verifying Neon, configure the reviewed branch and commands from [render.yaml](../render.yaml).
For the first deployment, use the dashboard's Web Service setup so the Free plan and env vars
can be checked before selecting **Deploy Web Service**. For an existing service, save settings
without deploying, then use **Manual Deploy** for the reviewed revision.

Enter the direct TLS connection string as the `DATABASE_URL` secret in Render. Confirm the
instance type is **Free**, Auto-Deploy is **Off**, `DOCFLOW_MODE=synthetic-read-only` and the health
check path is `/readyz`. Leave `DOCFLOW_LOCAL_REVIEW_PASSWORD` absent. The build command only
installs dependencies. The start command only launches Uvicorn. If a service setting requires
a paid plan, stop and review the configuration.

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

### Hosted cold start

After an idle period long enough for the Free service to spin down, send one request to the
reviewed staging service and measure the time until the fixed walkthrough returns 200. Allow
for the wake-up instead of repeatedly probing it.

```sh
curl --max-time 120 -fsS -o /dev/null -w 'HTTP %{http_code} in %{time_total}s\n' "${demo_base%/}/"
curl -fsS "${demo_base%/}/healthz"
curl -fsS "${demo_base%/}/readyz"
```

Set `demo_base` to the hosted base URL before running these checks. Confirm readiness returns
200 after wake-up, all six examples render, and the route smoke still passes. Record timing
and results. Check keyboard scrolling, visible focus where applicable, and heading order
before sharing. If readiness stays unavailable after startup, check the Neon endpoint, TLS,
migration and seed before retrying.

### Rollback or restore

Record the running application revision, `alembic current`, the database identity and the
backup location before a release. If a bad release leaves a compatible schema, use Render
rollback to the last known good **read-only staging** deploy. Confirm compatibility with that
revision's expected schema and run the health and route smoke again. The PR #11 base predates
the read-only staging entry point. On the first staging release, suspend the service if
rollback is needed and use the restore procedure.

For an incompatible schema or suspected corruption, suspend the staging service while
recovering. Export a pre-release custom-format dump using a PostgreSQL client matching the
server major version. Keep the dump in private storage. Use a fresh database in a Neon Free project for restore.
Set `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, `PGSSLMODE=verify-full`, and a trust root
such as `PGSSLROOTCERT=system` with a supporting client. Supply credentials through the
client's password prompt or private password file. Verify source and target before each step:

```sh
# PGDATABASE points at the existing dedicated staging database.
psql -X -v ON_ERROR_STOP=1 -Atc 'SELECT current_database(), current_user'
(umask 077 && pg_dump --format=custom --no-owner --no-privileges -f docflow-staging.dump)

# Create a fresh Neon Free database and set PGDATABASE and the other PG settings
# to that target before running restore.
psql -X -v ON_ERROR_STOP=1 -Atc 'SELECT current_database(), current_user'
pg_restore --no-owner --no-privileges --exit-on-error --single-transaction \
  --dbname="$PGDATABASE" docflow-staging.dump
psql -X -v ON_ERROR_STOP=1 -Atc 'SELECT version_num FROM alembic_version'
```

Verify the restored schema and fee seed, then validate the restored copy using the staging
factory from a compatible read-only revision. Update Render's `DATABASE_URL` secret only after
validating the target. Resume with the compatible revision, deploy manually if needed, and
repeat health and route smoke. Confirm the saved synthetic result on a private
test copy if the backup contains submissions. Retain the previous database until recovery is
accepted. If there is no usable backup and the environment is entirely synthetic, build a
new dedicated empty database using the compatible revision's migrations and seed. Keep
in-place destructive downgrades out of the staging recovery path.

### Troubleshooting

Check env settings, the migration revision, and readiness before retrying startup. Capture
a request ID and category in incident notes. Keep DSNs and raw evidence out of logs and notes.
For local extraction issues, compare the deterministic version and known synthetic fixture.
