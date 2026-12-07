"""Preserve the version 3 selector for the frozen M3.4 and M3.5 reports."""

import re
from dataclasses import dataclass, field
from typing import Literal

from docflow.application.submissions import ReceiptExtraction
from docflow.domain.registration import EvidenceField, Finding, Receipt
from docflow.infrastructure.extraction.pdf import extract_pages, page_text, payment_values

EXTRACTOR_VERSION = 3

HISTORICAL_HEADING = re.compile(
    r"(?:(?:historical|past|prior|previous|archived)\s+"
    r"(?:(?:billing\s+)?periods?|payments?|transactions?|records?)\b"
    r"|(?:payment|transaction)\s+history\b)",
    re.IGNORECASE | re.ASCII,
)
CURRENT_HEADING = re.compile(
    r"current\s+(?:(?:billing\s+)?periods?|payments?|transactions?|records?)\b",
    re.IGNORECASE | re.ASCII,
)
MONEY_CELL = re.compile(
    r"(?:[A-Z]{3}\s+[0-9]+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?\s+[A-Z]{3})",
    re.IGNORECASE | re.ASCII,
)

Section = Literal["unmarked", "current", "historical"]


@dataclass
class PaymentRecord:
    section: Section
    lines: list[tuple[int, int]] = field(default_factory=list)
    values: dict[EvidenceField, set[int | str]] = field(default_factory=dict)
    opaque: bool = False

    def add(self, page: int, line: int, values: dict[EvidenceField, set[int | str]]) -> None:
        self.lines.append((page, line))
        for name, candidates in values.items():
            self.values.setdefault(name, set()).update(candidates)


def _ambiguous() -> tuple[ReceiptExtraction, tuple[str, ...]]:
    return (
        ReceiptExtraction(
            Receipt(None, None, None, {}, readable=True),
            (Finding("ambiguous_payment_context"),),
        ),
        (),
    )


def select_current_payment(pages: tuple[str, ...]) -> tuple[ReceiptExtraction, tuple[str, ...]]:
    """Return rules-only extraction and text eligible for optional recovery."""
    records: list[PaymentRecord] = []
    section: Section = "unmarked"
    record: PaymentRecord | None = None
    historical_heading = current_heading = False
    lines_by_page = [page.splitlines(keepends=True) for page in pages]
    for page_index, lines in enumerate(lines_by_page):
        for line_index, line in enumerate(lines):
            excerpt = line.splitlines()[0].strip(" \t")
            if HISTORICAL_HEADING.match(excerpt):
                section, record, historical_heading = "historical", None, True
            elif CURRENT_HEADING.match(excerpt):
                section, record, current_heading = "current", None, True
            if "|" in excerpt and any(
                MONEY_CELL.fullmatch(cell) or any(payment_values(cell).values())
                for part in excerpt.split("|")
                if (cell := part.strip())
            ):
                records.append(PaymentRecord(section, opaque=True))
                record = None
                continue
            values = payment_values(excerpt)
            if any(values.values()):
                if record is None:
                    record = PaymentRecord(section)
                    records.append(record)
                record.add(page_index, line_index, values)
            else:
                record = None

    candidates = [item for item in records if item.section != "historical"]
    if not candidates and not (historical_heading or current_heading):
        return ReceiptExtraction(extract_pages(pages)), pages
    if len(candidates) != 1:
        return _ambiguous()
    selected = candidates[0]
    if (
        selected.opaque
        or ((historical_heading or current_heading) and selected.section != "current")
        or any(len(values) > 1 for values in selected.values.values())
    ):
        return _ambiguous()

    # Keep only the selected record as extraction evidence. Blanking other lines
    # preserves page numbers and the offset of evidence within the adapter's budget.
    eligible = set(selected.lines)
    scoped = tuple(
        "".join(
            line if (page_index, line_index) in eligible else _blank_line(line)
            for line_index, line in enumerate(lines)
        )
        for page_index, lines in enumerate(lines_by_page)
    )
    return ReceiptExtraction(extract_pages(scoped)), scoped if historical_heading else pages


def _blank_line(line: str) -> str:
    length = len(line.splitlines()[0])
    return " " * length + line[length:]


def extract_current_receipt(pdf: bytes) -> ReceiptExtraction:
    extraction, _ = select_current_payment(tuple(page_text(pdf)))
    return extraction
