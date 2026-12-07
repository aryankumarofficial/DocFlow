import os

from sqlalchemy.engine import URL, make_url


def postgres_url() -> URL:
    value = os.environ.get("DATABASE_URL")
    if not value:
        raise RuntimeError("Set DATABASE_URL to a DocFlow PostgreSQL database.")
    url = make_url(value)
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("DATABASE_URL must use the postgresql+psycopg driver.")
    return url
