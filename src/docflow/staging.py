import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import ArgumentError

from docflow.infrastructure.db.readiness import staging_ready
from docflow.infrastructure.db.settings import postgres_url

templates = Jinja2Templates(directory=Path(__file__).parent / "web" / "templates")


def create_app() -> FastAPI:
    if os.environ.get("DOCFLOW_MODE") != "synthetic-read-only":
        raise RuntimeError("Set DOCFLOW_MODE to synthetic-read-only for the staging app.")
    if os.environ.get("DOCFLOW_LOCAL_REVIEW_PASSWORD") is not None:
        raise RuntimeError("Remove DOCFLOW_LOCAL_REVIEW_PASSWORD from the staging environment.")
    try:
        database = postgres_url()
        if not database.host or not database.database:
            raise ValueError
    except (ArgumentError, ValueError):
        raise RuntimeError("Set a valid DATABASE_URL for staging PostgreSQL.") from None

    app = FastAPI(title="DocFlow synthetic demo", openapi_url=None, docs_url=None, redoc_url=None)

    @app.get("/", response_class=HTMLResponse)
    def demo(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "staging_demo.html")

    @app.get("/healthz")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readiness() -> JSONResponse:
        ready = await staging_ready(database)
        return JSONResponse(
            {"status": "ready" if ready else "unavailable"},
            status_code=200 if ready else 503,
            headers={"Cache-Control": "no-store"},
        )

    return app
