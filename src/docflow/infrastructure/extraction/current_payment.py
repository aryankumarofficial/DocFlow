"""Select a single payment record before extracting values."""

import re
from dataclasses import dataclass, field
from typing import Literal

from docflow.application.submissions import ReceiptExtraction
from docflow.domain.registration import EvidenceField, Finding, Receipt
from docflow.infrastructure.extraction.pdf import (
    MAX_EXCERPT_CHARACTERS,
    extract_pages,
    page_text,
    payment_line,
    payment_values,
)

EXTRACTOR_VERSION = 5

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

ENTRY_HEADING = re.compile(
    r"(?:item|entry|(?:payment[ \t]+)?record)[ \t]+(?P<identifier>[A-Z0-9][A-Z0-9_-]*)"
    r"(?:[ \t]*/[ \t]*(?P<role>.+))?",
    re.IGNORECASE | re.ASCII,
)
SUPERSEDED_HEADING = re.compile(
    r"superseded\s+(?:copy|payments?|transactions?|records?)\b"
    r"|(?:file|archive|retained|reference)\s+copy\b.*\(superseded\)[ \t]*$",
    re.IGNORECASE | re.ASCII,
)
BRACKET_FIELD = re.compile(
    r"(?P<label>[A-Z]+(?:[ \t]+[A-Z]+)*)[ \t]+\[(?P<value>[^\[\]]+)\]",
    re.IGNORECASE | re.ASCII,
)
BRACKET_SEPARATOR = re.compile(r"(?<=\])[ \t]+")
BRACKET_AMOUNT = re.compile(
    r"(?:amount received|(?:received|applied|posted) funds|funds (?:received|applied|posted))"
)
BRACKET_REFERENCE = re.compile(r"(?:(?:payment|transfer|settlement) trace|trace number)")
PAYMENT_LABEL_CUE = re.compile(
    r"\b(?:credit|funds|paid|payment|remittance|settlement|trace|transfer)\b"
)
CURRENT_ROLES = {"current", "applied", "applied to this submission"}
HISTORICAL_ROLES = {"archived", "historical", "superseded"}
COMPETING_ROLES = {"candidate", "pending", "unresolved"}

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


def _heading(excerpt: str) -> tuple[Section, bool] | None:
    if HISTORICAL_HEADING.match(excerpt) or SUPERSEDED_HEADING.match(excerpt):
        return "historical", False
    if CURRENT_HEADING.match(excerpt):
        return "current", True
    if entry := ENTRY_HEADING.fullmatch(excerpt):
        role = " ".join((entry["role"] or "").lower().split())
        if role in HISTORICAL_ROLES:
            return "historical", False
        if role in CURRENT_ROLES:
            return "current", True
        # A status or record identifier distinguishes entries from page titles.
        identifier = entry["identifier"]
        if (
            role in COMPETING_ROLES
            or len(identifier) == 1
            or any(char.isdigit() for char in identifier)
        ):
            return "unmarked", True
    return None


def _bracket_fields(excerpt: str) -> list[re.Match[str]]:
    parts = BRACKET_SEPARATOR.split(excerpt)
    fields = [BRACKET_FIELD.fullmatch(part) for part in parts]
    return [item for item in fields if item is not None] if all(fields) else []


def _bracket_payment(fields: list[re.Match[str]]) -> dict[EvidenceField, set[int | str]]:
    values: dict[EvidenceField, set[int | str]] = {}
    for item in fields:
        label = " ".join(item["label"].lower().split())
        if BRACKET_AMOUNT.fullmatch(label):
            parsed = payment_values(f"Amount paid: {item['value']}")
            if not parsed.get("amount_minor"):
                return {}
        elif BRACKET_REFERENCE.fullmatch(label):
            parsed = payment_values(f"Payment reference: {item['value']}")
            if not parsed.get("reference"):
                return {}
        else:
            return {}
        for name, candidates in parsed.items():
            values.setdefault(name, set()).update(candidates)
    return values


def _could_be_bracket_payment(fields: list[re.Match[str]]) -> bool:
    for item in fields:
        label = " ".join(item["label"].lower().split())
        if BRACKET_AMOUNT.fullmatch(label) or BRACKET_REFERENCE.fullmatch(label):
            return True
        if PAYMENT_LABEL_CUE.search(label) and (
            MONEY_CELL.fullmatch(item["value"]) or "trace" in label
        ):
            return True
    return False


def _explicit_current_line(excerpt: str) -> tuple[int | None, set[str], str | None]:
    values = _bracket_payment(_bracket_fields(excerpt))
    if not values:
        return payment_line(excerpt)
    amount = next(iter(values.get("amount_minor", ())), None)
    reference = next(iter(values.get("reference", ())), None)
    currencies = {code for code in values.get("currency", ()) if isinstance(code, str)}
    return (
        amount if isinstance(amount, int) else None,
        currencies,
        reference if isinstance(reference, str) else None,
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
            if heading := _heading(excerpt):
                section, creates_record = heading
                historical_heading |= section == "historical"
                current_heading |= section == "current"
                record = PaymentRecord(section) if creates_record else None
                if record is not None:
                    records.append(record)

            if "|" in excerpt and any(
                MONEY_CELL.fullmatch(cell) or any(payment_values(cell).values())
                for part in excerpt.split("|")
                if (cell := part.strip())
            ):
                records.append(PaymentRecord(section, opaque=True))
                record = None
                continue

            values = payment_values(excerpt)
            fields = _bracket_fields(excerpt)
            bracket_values = (
                _bracket_payment(fields) if len(excerpt) <= MAX_EXCERPT_CHARACTERS else {}
            )
            # A payment-shaped line can block selection without supplying any value.
            opaque = not bracket_values and _could_be_bracket_payment(fields)
            if any(values.values()) or bracket_values or opaque:
                if record is None:
                    record = PaymentRecord(section)
                    records.append(record)
                record.opaque |= opaque
                record.add(page_index, line_index, bracket_values or values)
            elif record is not None and record.lines:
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
    if not selected.lines:
        return ReceiptExtraction(Receipt(None, None, None, {}, readable=True)), scoped
    if selected.section == "current":
        return ReceiptExtraction(extract_pages(scoped, _explicit_current_line)), scoped
    return ReceiptExtraction(extract_pages(scoped)), pages


def _blank_line(line: str) -> str:
    length = len(line.splitlines()[0])
    return " " * length + line[length:]


def extract_current_receipt(pdf: bytes) -> ReceiptExtraction:
    extraction, _ = select_current_payment(tuple(page_text(pdf)))
    return extraction
