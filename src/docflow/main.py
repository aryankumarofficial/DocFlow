import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from docflow.application.reviews import Reviewer, Reviews
from docflow.application.submissions import Intake, ReceiptChecks
from docflow.infrastructure.db.reviews import PostgresReviews
from docflow.infrastructure.db.settings import postgres_url
from docflow.infrastructure.db.submissions import Postgres
from docflow.infrastructure.extraction.current_payment import (
    EXTRACTOR_VERSION,
    extract_current_receipt,
)
from docflow.infrastructure.extraction.fallback import (
    FALLBACK_EXTRACTOR_VERSION,
    ExtractionProvider,
    ReceiptFallback,
)
from docflow.web.reviewer_context import LocalReviewerContext
from docflow.web.reviews import router_for as review_router_for
from docflow.web.routes import request_error_handler, router_for
from docflow.web.uploads import RequestError

DEMO_WORKSPACE = "demo"
DEMO_PROVIDER_NAMESPACE = "training-demo"


def create_app(
    database_url: URL | None = None, *, fallback_provider: ExtractionProvider | None = None
) -> FastAPI:
    if "DOCFLOW_MODE" in os.environ:
        raise RuntimeError("Use docflow.staging:create_app when DOCFLOW_MODE is set.")
    # The PDF parser can include document-sourced text in diagnostics.
    parser_logger = logging.getLogger("pypdf")
    parser_logger.propagate = False
    if not parser_logger.handlers:
        parser_logger.addHandler(logging.NullHandler())
    engine = create_engine(
        database_url or postgres_url(), isolation_level="READ COMMITTED", hide_parameters=True
    )
    fallback = ReceiptFallback(fallback_provider) if fallback_provider is not None else None
    checks = ReceiptChecks(
        fallback if fallback is not None else extract_current_receipt,
        FALLBACK_EXTRACTOR_VERSION if fallback is not None else EXTRACTOR_VERSION,
        provider_namespace=DEMO_PROVIDER_NAMESPACE,
    )
    intake = Intake(Postgres(engine, DEMO_WORKSPACE).transaction, checks)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="DocFlow", lifespan=lifespan)
    context = LocalReviewerContext(
        Reviewer(DEMO_WORKSPACE, "demo-reviewer"), os.environ.get("DOCFLOW_LOCAL_REVIEW_PASSWORD")
    )
    app.include_router(router_for(intake, context.is_available))
    app.include_router(
        review_router_for(Reviews(PostgresReviews(engine).transaction, checks), context)
    )
    app.add_exception_handler(RequestError, request_error_handler)
    return app
