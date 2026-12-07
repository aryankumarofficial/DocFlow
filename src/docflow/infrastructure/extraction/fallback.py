import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from docflow.application.submissions import MAX_RECEIPT_PAGES, ReceiptExtraction
from docflow.domain.registration import Evidence, EvidenceField, Finding, Receipt
from docflow.infrastructure.extraction.current_payment import select_current_payment
from docflow.infrastructure.extraction.pdf import (
    MAX_EXCERPT_CHARACTERS,
    SUPPORTED_CURRENCIES,
    extract_pages,
    page_text,
    payment_values,
)

FALLBACK_EXTRACTOR_VERSION = 4
LEGACY_FALLBACK_EXTRACTOR_VERSION = 2
PROVIDER_PAGE_CHARACTERS = 4_000
FIELDS: tuple[EvidenceField, ...] = ("amount_minor", "currency", "reference")
HISTORICAL_PAYMENT = re.compile(
    r"\b(?:(?:past|prior|previous|historical)\s+(?:payments?|transactions?)"
    r"|(?:payment|transaction)\s+history)\b",
    re.IGNORECASE | re.ASCII,
)


@dataclass(frozen=True)
class ReceiptPage:
    number: int
    text: str


class ExtractionProvider(Protocol):
    async def extract(self, pages: tuple[ReceiptPage, ...], schema: dict[str, object]) -> object:
        """Return candidate data. Implementations must cooperate with async cancellation."""


@dataclass(frozen=True)
class FakeExtractionProvider:
    response: object

    async def extract(self, pages: tuple[ReceiptPage, ...], schema: dict[str, object]) -> object:
        return self.response


class StrictObject(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="always")


class CandidateEvidence(StrictObject):
    page: Annotated[int, Field(ge=1, le=MAX_RECEIPT_PAGES)]
    snippet: Annotated[str, Field(min_length=1, max_length=MAX_EXCERPT_CHARACTERS)]


class AmountCandidate(StrictObject):
    value: Annotated[int, Field(ge=0, le=99_999_999_999)]
    evidence: CandidateEvidence


class TextCandidate(StrictObject):
    value: Annotated[str, Field(min_length=1, max_length=MAX_EXCERPT_CHARACTERS)]
    evidence: CandidateEvidence


class FallbackResponse(StrictObject):
    amount_minor: AmountCandidate | None
    currency: TextCandidate | None
    reference: TextCandidate | None


def _ambiguous_context(pages: tuple[str, ...]) -> bool:
    observed: dict[EvidenceField, set[int | str]] = {field: set() for field in FIELDS}
    for text in pages:
        if HISTORICAL_PAYMENT.search(text):
            return True
        for line in text.splitlines():
            for field, values in payment_values(line.strip(" \t")).items():
                observed[field].update(values)
                if len(observed[field]) > 1:
                    return True
    return False


def legacy_payment_context(pages: tuple[str, ...]) -> tuple[ReceiptExtraction, tuple[str, ...]]:
    """Keep the M3.3 comparison reproducible with its original guard and parser."""
    receipt = extract_pages(pages)
    if receipt.readable and _ambiguous_context(pages):
        return (
            ReceiptExtraction(
                Receipt(None, None, None, {}, readable=True),
                (Finding("ambiguous_payment_context"),),
            ),
            (),
        )
    return ReceiptExtraction(receipt), pages


def _bounded_text(text: str) -> str:
    if len(text) <= PROVIDER_PAGE_CHARACTERS:
        return text
    # Drop a partial final line so transport truncation cannot change the evidence.
    return text[:PROVIDER_PAGE_CHARACTERS].rpartition("\n")[0]


def _supported_evidence(
    pages: tuple[ReceiptPage, ...],
    candidate: AmountCandidate | TextCandidate,
    field: EvidenceField,
    value: int | str,
) -> Evidence | None:
    quote = candidate.evidence
    if quote.page > len(pages):
        return None
    page = pages[quote.page - 1]
    values = payment_values(quote.snippet)
    if values.get(field) != {value}:
        return None
    if not any(quote.snippet == line.strip(" \t") for line in page.text.splitlines()):
        return None
    return Evidence(page.number, quote.snippet)


def _recover(
    receipt: Receipt, pages: tuple[ReceiptPage, ...], response: FallbackResponse
) -> Receipt:
    amount, currency, reference = receipt.amount_minor, receipt.currency, receipt.reference
    evidence = receipt.evidence.copy()
    if amount is None and (candidate_amount := response.amount_minor) is not None:
        if item := _supported_evidence(
            pages, candidate_amount, "amount_minor", candidate_amount.value
        ):
            amount = candidate_amount.value
            evidence["amount_minor"] = item
    if currency is None and (candidate_currency := response.currency) is not None:
        code = candidate_currency.value.strip().upper()
        if code in SUPPORTED_CURRENCIES:
            if item := _supported_evidence(pages, candidate_currency, "currency", code):
                currency = code
                evidence["currency"] = item
    if reference is None and (candidate_reference := response.reference) is not None:
        token = candidate_reference.value.strip()
        if item := _supported_evidence(pages, candidate_reference, "reference", token):
            reference = token
            evidence["reference"] = item
    return Receipt(amount, currency, reference, evidence, receipt.readable)


@dataclass(frozen=True)
class ReceiptFallback:
    provider: ExtractionProvider
    timeout_seconds: float = 1.0
    prepare: Callable[[tuple[str, ...]], tuple[ReceiptExtraction, tuple[str, ...]]] = (
        select_current_payment
    )

    async def _request(self, pages: tuple[ReceiptPage, ...]) -> object:
        schema = FallbackResponse.model_json_schema()
        async with asyncio.timeout(self.timeout_seconds) as deadline:
            response = await self.provider.extract(pages, schema)
        if deadline.expired():
            raise TimeoutError
        return response

    def __call__(self, pdf: bytes) -> ReceiptExtraction:
        extraction, text = self.prepare(tuple(page_text(pdf)))
        receipt = extraction.receipt
        if extraction.findings or not receipt.readable:
            return extraction
        if all(field in receipt.evidence for field in FIELDS):
            return extraction

        pages = tuple(ReceiptPage(i, _bounded_text(page)) for i, page in enumerate(text, 1))
        if not any(page.text.strip() for page in pages):
            return ReceiptExtraction(receipt)
        try:
            raw = asyncio.run(self._request(pages))
        except (Exception, asyncio.CancelledError):
            # Provider diagnostics may contain untrusted receipt text.
            return ReceiptExtraction(receipt, (Finding("extraction_fallback_failed"),))
        try:
            response = FallbackResponse.model_validate(raw)
        except ValidationError:
            return ReceiptExtraction(receipt, (Finding("extraction_fallback_failed"),))
        return ReceiptExtraction(_recover(receipt, pages, response))
