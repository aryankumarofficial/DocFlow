from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, cast
from urllib.parse import urlencode
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from docflow.application.reviews import (
    CheckResult,
    Decision,
    InboxCursor,
    InboxItem,
    InvalidNote,
    ReplacementAlreadyUploaded,
    ReplacementIneligible,
    ReplacementLink,
    ReviewConflict,
    ReviewDetail,
    Reviewer,
    ReviewEvent,
    Reviews,
    ReviewState,
)
from docflow.application.submissions import (
    IdempotencyConflict,
    InvalidReceipt,
    ReceiptLimitExceeded,
    SubmissionNotFound,
)
from docflow.web.reviewer_context import LocalReviewerContext
from docflow.web.routes import templates
from docflow.web.uploads import RequestError, read_replacement_upload
from docflow.web.views import SubmissionView

PAGE_SIZE = 20
NO_STORE = {"Cache-Control": "no-store"}
CHECK_LABELS = {"checks_passed": "Checks passed", "needs_review": "Needs review"}
STATE_LABELS = {
    "pending": "Pending",
    "approved": "Approved",
    "rejected": "Rejected",
    "replacement_requested": "Replacement requested",
}
DECISION_LABELS = {
    "approve": "Approve",
    "reject": "Reject",
    "request_replacement": "Request replacement",
}


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Decision
    note: str | None = None
    expected_revision: int = Field(ge=0, le=2_147_483_647)


@dataclass(frozen=True)
class InboxPage:
    items: tuple[InboxItem, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class ReviewView:
    submission: SubmissionView
    review_state: ReviewState
    revision: int
    history: tuple[ReviewEvent, ...]
    replaces: ReplacementLink | None
    replacements: tuple[ReplacementLink, ...]

    @property
    def can_upload_replacement(self) -> bool:
        return self.review_state == "replacement_requested" and all(
            link.request_revision != self.revision for link in self.replacements
        )

    @classmethod
    def from_detail(cls, detail: ReviewDetail) -> "ReviewView":
        return cls(
            SubmissionView.from_result(detail.result),
            detail.position.state,
            detail.position.revision,
            detail.history,
            detail.replaces,
            detail.replacements,
        )


def _read_cursor(raw: str | None) -> InboxCursor | None:
    if raw is None:
        return None
    try:
        if len(raw) > 90:
            raise ValueError
        instant, identifier = raw.split("~", maxsplit=1)
        created_at = datetime.fromisoformat(instant)
        if created_at.tzinfo != UTC or created_at.isoformat() != instant:
            raise ValueError
        return InboxCursor(created_at, UUID(identifier))
    except ValueError:
        raise RequestError(422, "invalid_filter", "Invalid inbox cursor.", "cursor") from None


def _inbox_page(
    reviews: Reviews,
    reviewer: Reviewer,
    result: str,
    review_state: str,
    cursor: str | None,
) -> InboxPage:
    if result and result not in CHECK_LABELS:
        raise RequestError(422, "invalid_filter", "Choose a valid check result.", "result")
    if review_state and review_state not in STATE_LABELS:
        raise RequestError(422, "invalid_filter", "Choose a valid review state.", "review_state")
    items = reviews.inbox(
        reviewer,
        cast(CheckResult, result) if result else None,
        cast(ReviewState, review_state) if review_state else None,
        _read_cursor(cursor),
        PAGE_SIZE + 1,
    )
    if len(items) <= PAGE_SIZE:
        return InboxPage(items, None)
    last = items[PAGE_SIZE - 1]
    return InboxPage(items[:PAGE_SIZE], f"{last.created_at.astimezone(UTC).isoformat()}~{last.id}")


def _submission_id(raw: str) -> UUID:
    try:
        return UUID(raw)
    except ValueError:
        raise _not_found() from None


def _not_found() -> RequestError:
    return RequestError(404, "submission_not_found", "Submission not found.")


async def _read_decision(request: Request) -> DecisionBody:
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/json":
        raise RequestError(415, "unsupported_media", "Submit decisions as JSON.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 32_768:
            raise RequestError(413, "decision_limit", "The decision request is too large.")
        body.extend(chunk)
    try:
        return DecisionBody.model_validate_json(body)
    except ValidationError:
        raise RequestError(
            422,
            "invalid_decision",
            "Provide a valid decision, optional note, and expected revision.",
        ) from None


def router_for(reviews: Reviews, context: LocalReviewerContext) -> APIRouter:
    router = APIRouter()

    def detail(reviewer: Reviewer, submission_id: str) -> ReviewView:
        try:
            return ReviewView.from_detail(reviews.detail(reviewer, _submission_id(submission_id)))
        except SubmissionNotFound:
            raise _not_found() from None

    @router.get("/v1/submissions")
    def list_submissions(
        response: Response,
        reviewer: Annotated[Reviewer, Depends(context.resolve)],
        result: str = "",
        review_state: str = "",
        cursor: str | None = None,
    ) -> InboxPage:
        response.headers.update(NO_STORE)
        return _inbox_page(reviews, reviewer, result, review_state, cursor)

    @router.get("/v1/submissions/{submission_id}/review")
    def get_review(
        response: Response,
        submission_id: str,
        reviewer: Annotated[Reviewer, Depends(context.resolve)],
    ) -> ReviewView:
        response.headers.update(NO_STORE)
        return detail(reviewer, submission_id)

    @router.post(
        "/v1/submissions/{submission_id}/review",
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": DecisionBody.model_json_schema()}},
            }
        },
    )
    def decide(
        response: Response,
        submission_id: str,
        reviewer: Annotated[Reviewer, Depends(context.resolve)],
        body: Annotated[DecisionBody, Depends(_read_decision)],
    ) -> ReviewEvent:
        try:
            event = reviews.decide(
                reviewer,
                _submission_id(submission_id),
                body.decision,
                body.note,
                body.expected_revision,
            )
        except SubmissionNotFound:
            raise _not_found() from None
        except InvalidNote as exc:
            raise RequestError(422, "invalid_note", str(exc), "note") from None
        except ReviewConflict:
            raise RequestError(
                409, "stale_review", "Another decision was saved. Review the latest state."
            ) from None
        response.headers.update(NO_STORE)
        return event

    @router.post(
        "/v1/submissions/{submission_id}/replacements",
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
                            "required": ["expected_revision", "receipt"],
                            "properties": {
                                "expected_revision": {"type": "integer", "minimum": 0},
                                "receipt": {"type": "string", "format": "binary"},
                            },
                        },
                    }
                },
            },
        },
    )
    async def upload_replacement(
        request: Request,
        response: Response,
        submission_id: str,
        reviewer: Annotated[Reviewer, Depends(context.resolve)],
    ) -> SubmissionView:
        original_id = _submission_id(submission_id)
        key = request.headers.get("Idempotency-Key", "")
        revision, pdf = await read_replacement_upload(request, key)
        try:
            result, created = await run_in_threadpool(
                reviews.replace, reviewer, original_id, revision, key, pdf
            )
        except SubmissionNotFound:
            raise _not_found() from None
        except IdempotencyConflict:
            raise RequestError(
                409, "idempotency_conflict", "This upload key already belongs to different input."
            ) from None
        except ReviewConflict:
            raise RequestError(
                409, "stale_review", "Another decision was saved. Refresh to see the latest state."
            ) from None
        except ReplacementIneligible:
            raise RequestError(
                409, "replacement_not_requested", "This attempt has no active replacement request."
            ) from None
        except ReplacementAlreadyUploaded:
            raise RequestError(
                409,
                "replacement_already_uploaded",
                "A replacement was already uploaded. Refresh to open it.",
            ) from None
        except InvalidReceipt as exc:
            raise RequestError(422, "invalid_pdf", str(exc), "receipt") from None
        except ReceiptLimitExceeded as exc:
            raise RequestError(413, "receipt_limit", str(exc), "receipt") from None
        response.status_code = 201 if created else 200
        response.headers.update(NO_STORE)
        response.headers["Location"] = str(request.url_for("get_review", submission_id=result.id))
        return SubmissionView.from_result(result)

    @router.get("/review", response_class=HTMLResponse)
    def inbox(
        request: Request,
        reviewer: Annotated[Reviewer, Depends(context.resolve)],
        result: str = "",
        review_state: str = "",
        cursor: str | None = None,
    ) -> Response:
        page = InboxPage((), None)
        error = None
        next_url = None
        try:
            page = _inbox_page(reviews, reviewer, result, review_state, cursor)
            if page.next_cursor:
                query = urlencode(
                    {"result": result, "review_state": review_state, "cursor": page.next_cursor}
                )
                next_url = f"/review?{query}"
        except RequestError as exc:
            error = exc.message
        return templates.TemplateResponse(
            request,
            "review_inbox.html",
            {
                "page": page,
                "next_url": next_url,
                "error": error,
                "check_labels": CHECK_LABELS,
                "state_labels": STATE_LABELS,
                "result": result,
                "review_state": review_state,
            },
            status_code=422 if error else 200,
            headers=NO_STORE,
        )

    @router.get("/review/{submission_id}", response_class=HTMLResponse)
    def review_page(
        request: Request,
        submission_id: str,
        reviewer: Annotated[Reviewer, Depends(context.resolve)],
        stale: bool = False,
    ) -> Response:
        try:
            view = detail(reviewer, submission_id)
        except RequestError as exc:
            return templates.TemplateResponse(
                request,
                "review_inbox.html",
                {"error": exc.message},
                status_code=exc.status,
                headers=NO_STORE,
            )
        return templates.TemplateResponse(
            request,
            "review_detail.html",
            {
                "view": view,
                "submission": view.submission,
                "stale": stale,
                "replacement_key": uuid4() if view.can_upload_replacement else None,
                "state_labels": STATE_LABELS,
                "decision_labels": DECISION_LABELS,
            },
            headers=NO_STORE,
        )

    return router
