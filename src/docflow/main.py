import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from docflow.application.submissions import Intake
from docflow.infrastructure.db.settings import postgres_url
from docflow.infrastructure.db.submissions import Postgres
from docflow.infrastructure.extraction.pdf import EXTRACTOR_VERSION, extract_receipt
from docflow.web.routes import request_error_handler, router_for
from docflow.web.uploads import RequestError

DEMO_WORKSPACE = "demo"


def create_app(database_url: URL | None = None) -> FastAPI:
    # The PDF parser can include document-sourced text in diagnostics.
    parser_logger = logging.getLogger("pypdf")
    parser_logger.propagate = False
    if not parser_logger.handlers:
        parser_logger.addHandler(logging.NullHandler())
    engine = create_engine(
        database_url or postgres_url(), isolation_level="READ COMMITTED", hide_parameters=True
    )
    intake = Intake(
        Postgres(engine, DEMO_WORKSPACE).transaction, extract_receipt, EXTRACTOR_VERSION
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="DocFlow", lifespan=lifespan)
    app.include_router(router_for(intake))
    app.add_exception_handler(RequestError, request_error_handler)
    return app
