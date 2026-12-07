import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import uuid4

from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request

from docflow.application.submissions import MAX_RECEIPT_BYTES, Registration

# Allow bounded multipart overhead in addition to the exact receipt limit.
MAX_BODY_BYTES = MAX_RECEIPT_BYTES + 16_384
REGISTRATION_FIELDS = ("external_registration_id", "event_id", "ticket_category")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
KEY = re.compile(r"[!-~]{1,128}")


@dataclass
class RequestError(Exception):
    status: int
    code: str
    message: str
    field: str | None = None
    headers: dict[str, str] | None = None

    def payload(self) -> dict[str, str]:
        error = {"code": self.code, "message": self.message, "request_id": str(uuid4())}
        if self.field:
            error["field"] = self.field
        return error


async def _bounded_body(request: Request) -> AsyncGenerator[bytes, None]:
    length = 0
    async for chunk in request.stream():
        length += len(chunk)
        if length > MAX_BODY_BYTES:
            raise RequestError(413, "receipt_limit", "The upload exceeds 5 MB.", "receipt")
        yield chunk


@asynccontextmanager
async def _multipart(
    request: Request, fields: tuple[str, ...], invalid_message: str
) -> AsyncGenerator[FormData, None]:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise RequestError(
            415, "unsupported_media", "Submit the receipt using multipart form data."
        )

    try:
        form = await MultiPartParser(
            request.headers,
            _bounded_body(request),
            max_files=1,
            max_fields=len(fields),
            max_part_size=4096,
        ).parse()
    except MultiPartException:
        raise RequestError(422, "invalid_form", invalid_message) from None
    try:
        if set(form) - {*fields, "receipt"}:
            raise RequestError(422, "invalid_form", "The upload contains an unexpected field.")
        yield form
    finally:
        await form.close()


def _validate_key(key: str) -> None:
    if not KEY.fullmatch(key):
        raise RequestError(
            422, "invalid_field", "Provide a valid Idempotency-Key.", "Idempotency-Key"
        )


async def read_upload(request: Request, key: str) -> tuple[Registration, bytes]:
    _validate_key(key)
    async with _multipart(
        request, REGISTRATION_FIELDS, "Provide the three registration fields and one PDF."
    ) as form:
        values = []
        for field in REGISTRATION_FIELDS:
            parts = form.getlist(field)
            if (
                len(parts) != 1
                or not isinstance(parts[0], str)
                or not IDENTIFIER.fullmatch(parts[0])
            ):
                raise RequestError(
                    422, "invalid_field", "Use 1–64 letters, digits, underscores or hyphens.", field
                )
            values.append(parts[0])
        return Registration(*values), await _read_receipt(form)


async def read_replacement_upload(request: Request, key: str) -> tuple[int, bytes]:
    _validate_key(key)
    field = "expected_revision"
    async with _multipart(request, (field,), "Provide the request revision and one PDF.") as form:
        parts = form.getlist(field)
        if (
            len(parts) != 1
            or not isinstance(parts[0], str)
            or not re.fullmatch(r"[0-9]{1,10}", parts[0])
            or int(parts[0]) > 2_147_483_647
        ):
            raise RequestError(422, "invalid_field", "Provide a valid request revision.", field)
        return int(parts[0]), await _read_receipt(form)


async def _read_receipt(form: FormData) -> bytes:
    receipts = form.getlist("receipt")
    if len(receipts) != 1 or not isinstance(receipts[0], UploadFile):
        raise RequestError(422, "invalid_field", "Choose one PDF receipt.", "receipt")
    receipt = receipts[0]
    if receipt.content_type not in {"application/pdf", "application/octet-stream"}:
        raise RequestError(415, "unsupported_media", "Choose a PDF receipt.", "receipt")
    data = await receipt.read(MAX_RECEIPT_BYTES + 1)
    if len(data) > MAX_RECEIPT_BYTES:
        raise RequestError(413, "receipt_limit", "The receipt exceeds 5 MB.", "receipt")
    return data
