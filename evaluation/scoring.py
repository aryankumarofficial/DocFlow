"""Compare extractor outputs with the frozen labels and the actual PDF text layer."""

import re
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

from docflow.domain.registration import Evidence, EvidenceField, Finding, Receipt, check_receipt
from docflow.infrastructure.extraction.pdf import extract_receipt
from evaluation.dataset import FEE, FIELDS, Case

type FieldValue = int | str | None


@dataclass(frozen=True)
class FieldScore:
    expected: FieldValue
    observed: FieldValue
    evidence: Evidence | None
    excerpt_on_page: bool
    evidence_supports: bool

    @property
    def exact(self) -> bool:
        return type(self.observed) is type(self.expected) and self.observed == self.expected


@dataclass(frozen=True)
class Observation:
    readable: bool
    findings: tuple[str, ...]
    fields: dict[EvidenceField, FieldScore]


def page_texts(pdf: bytes) -> tuple[str, ...]:
    return tuple(page.extract_text() for page in PdfReader(BytesIO(pdf), strict=True).pages)


def contains_excerpt(text: str, excerpt: str) -> bool:
    """Allow whitespace differences and require complete tokens in one contiguous span."""
    normalized = " ".join(excerpt.split())
    if not normalized:
        return False
    return re.search(rf"(?<!\S){re.escape(normalized)}(?!\S)", " ".join(text.split())) is not None


def score_field(
    expected: FieldValue,
    observed: FieldValue,
    evidence: Evidence | None,
    anchors: tuple[Evidence, ...],
    pages: tuple[str, ...],
) -> FieldScore:
    on_page = False
    supports = False
    if evidence is not None and 1 <= evidence.page <= len(pages):
        on_page = contains_excerpt(pages[evidence.page - 1], evidence.snippet)
        supports = (
            on_page
            and observed is not None
            and type(observed) is type(expected)
            and observed == expected
            and any(
                anchor.page == evidence.page and contains_excerpt(evidence.snippet, anchor.snippet)
                for anchor in anchors
            )
        )
    return FieldScore(expected, observed, evidence, on_page, supports)


def observe(case: Case, pdf: bytes) -> Observation:
    return score_receipt(case, page_texts(pdf), extract_receipt(pdf))


def score_receipt(
    case: Case, pages: tuple[str, ...], receipt: Receipt, extra_findings: tuple[Finding, ...] = ()
) -> Observation:
    findings = tuple(
        f"{finding.code}/{finding.field}" if finding.field else finding.code
        for finding in check_receipt(FEE, receipt) + extra_findings
    )
    fields = {
        field: score_field(
            getattr(case.expected, field),
            getattr(receipt, field),
            receipt.evidence.get(field),
            case.expected.evidence.get(field, ()),
            pages,
        )
        for field in FIELDS
    }
    return Observation(receipt.readable, findings, fields)
