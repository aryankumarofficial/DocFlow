from asyncio import timeout

import psycopg
from sqlalchemy.engine import URL

# Advance this with the schema required by the staged release.
STAGING_SCHEMA = "0005_replacement_links"

STAGING_CHECK = """
    SELECT (SELECT version_num FROM alembic_version) = %s
       AND COALESCE((
           SELECT version = 1 AND amount_minor = 49900 AND currency = 'INR'
           FROM workflow_configs
           WHERE workspace_id = 'demo' AND workflow = 'training_registration_v1'
             AND event_id = 'training-demo' AND ticket_category = 'standard'
           ORDER BY version DESC
           LIMIT 1
       ), false)
"""


async def staging_ready(database: URL) -> bool:
    dsn = database.set(drivername="postgresql").render_as_string(hide_password=False)
    try:
        async with timeout(3):
            async with await psycopg.AsyncConnection.connect(
                dsn,
                connect_timeout=2,
                options="-c statement_timeout=1000",
                autocommit=True,
            ) as connection:
                result = await connection.execute(STAGING_CHECK, (STAGING_SCHEMA,))
                row = await result.fetchone()
                return row is not None and row[0] is True
    except (psycopg.Error, TimeoutError):
        return False
