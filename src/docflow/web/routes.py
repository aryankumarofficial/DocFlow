from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from docflow.application.submissions import (
    IdempotencyConflict,
    Intake,
    InvalidReceipt,
    ReceiptLimitExceeded,
    SubmissionNotFound,
    UnknownFee,
)
from docflow.web.uploads import RequestError, read_upload
from docflow.web.views import SubmissionView

WEB_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=WEB_DIR / "templates")


def router_for(intake: Intake, review_available: Callable[[Request], bool]) -> APIRouter:
    router = APIRouter()

    async def submit(request: Request, key: str) -> tuple[SubmissionView, bool]:
        registration, data = await read_upload(request, key)
        try:
            result, created = await run_in_threadpool(intake.submit, registration, key, data)
        except IdempotencyConflict:
            raise RequestError(
                409, "idempotency_conflict", "This upload key already belongs to different input."
            ) from None
        except UnknownFee:
            raise RequestError(
                422,
                "unknown_fee",
                "No fee exists for this event and ticket category.",
                "ticket_category",
            ) from None
        except InvalidReceipt as exc:
            raise RequestError(422, "invalid_pdf", str(exc), "receipt") from None
        except ReceiptLimitExceeded as exc:
            raise RequestError(413, "receipt_limit", str(exc), "receipt") from None
        return SubmissionView.from_result(result), created

    def read(submission_id: str) -> SubmissionView:
        try:
            return SubmissionView.from_result(intake.read(UUID(submission_id)))
        except (ValueError, SubmissionNotFound):
            raise RequestError(404, "submission_not_found", "Submission not found.") from None

    @router.post(
        "/v1/submissions",
        status_code=201,
        response_model=SubmissionView,
        responses={200: {"model": SubmissionView}},
        openapi_extra={
            "parameters": [
                {
                    "name": "Idempotency-Key",
                    "in": "header",
                    "required": True,
                    "schema": {"type": "string", "maxLength": 128},
                }
            ],
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": [
                                "external_registration_id",
                                "event_id",
                                "ticket_category",
                                "receipt",
                            ],
                            "properties": {
                                "external_registration_id": {"type": "string"},
                                "event_id": {"type": "string"},
                                "ticket_category": {"type": "string"},
                                "receipt": {"type": "string", "format": "binary"},
                            },
                        },
                        "encoding": {"receipt": {"contentType": "application/pdf"}},
                    }
                },
            },
        },
    )
    async def create_submission(request: Request, response: Response) -> SubmissionView:
        result, created = await submit(request, request.headers.get("Idempotency-Key", ""))
        response.status_code = 201 if created else 200
        response.headers["Location"] = str(
            request.url_for("get_submission", submission_id=result.id)
        )
        return result

    @router.get("/v1/submissions/{submission_id}")
    def get_submission(submission_id: str) -> SubmissionView:
        return read(submission_id)

    @router.get("/", response_class=HTMLResponse, response_model=None)
    def upload_page(request: Request, attempt: UUID | None = None) -> Response:
        if attempt is None:
            return RedirectResponse(f"/?attempt={uuid4()}")
        return templates.TemplateResponse(request, "upload.html", {"attempt": attempt})

    @router.post("/", response_class=HTMLResponse, response_model=None)
    async def upload_form(request: Request, attempt: UUID) -> Response:
        try:
            result, _ = await submit(request, str(attempt))
        except RequestError as exc:
            return templates.TemplateResponse(
                request,
                "upload.html",
                {"attempt": attempt, "error": exc.payload()},
                status_code=exc.status,
            )
        return RedirectResponse(f"/submissions/{result.id}", status_code=303)

    @router.get("/submissions/{submission_id}", response_class=HTMLResponse)
    def result_page(request: Request, submission_id: str) -> Response:
        result = read(submission_id)
        return templates.TemplateResponse(
            request,
            "result.html",
            {"submission": result, "review_available": review_available(request)},
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/samples/{sample}")
    def sample_receipt(sample: str) -> FileResponse:
        if sample not in {"match", "mismatch"}:
            raise RequestError(404, "sample_not_found", "Sample not found.")
        return FileResponse(
            WEB_DIR / "samples" / f"{sample}.pdf",
            media_type="application/pdf",
            filename=f"docflow-{sample}.pdf",
        )

    return router


async def request_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestError)
    return JSONResponse(exc.payload(), status_code=exc.status, headers=exc.headers)
