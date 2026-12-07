import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[1]


def migrate(url: URL, *, revision: str = "head", verify_round_trip: bool = False) -> None:
    with pytest.MonkeyPatch.context() as env:
        env.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        config = Config(str(ROOT / "alembic.ini"))
        command.upgrade(config, revision)
        if verify_round_trip:
            command.downgrade(config, "base")
            command.upgrade(config, revision)


@contextmanager
def temporary_database() -> Iterator[URL]:
    target = os.environ.get("TEST_DATABASE_URL")
    if not target:
        pytest.skip("TEST_DATABASE_URL is required for real PostgreSQL checks.")
    url = make_url(target)
    if url.drivername != "postgresql+psycopg":
        pytest.fail("TEST_DATABASE_URL must use postgresql+psycopg.")
    name = f"docflow_test_{uuid4().hex}"
    admin_dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield url.set(database=name)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="module")
def database() -> Iterator[URL]:
    with temporary_database() as url:
        migrate(url, verify_round_trip=True)
        yield url
