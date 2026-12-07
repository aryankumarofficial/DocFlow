import re
from collections.abc import Callable, Iterable, Iterator
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import DependencyError, LimitReachedError, PdfReadError

from docflow.application.submissions import (
    MAX_RECEIPT_BYTES,
    MAX_RECEIPT_PAGES,
    InvalidReceipt,
    ReceiptLimitExceeded,
)
from docflow.domain.registration import Evidence, EvidenceField, Receipt

EXTRACTOR_VERSION = 1
MAX_PAGE_CHARACTERS = 50_000
MAX_EXCERPT_CHARACTERS = 160
SUPPORTED_CURRENCIES = {"INR", "USD", "EUR", "GBP"}

AMOUNT = re.compile(
    r"Amount[ \t]+paid[ \t]*:[ \t]*(?:(?P<prefix>[A-Z]{3})[ \t]+)?"
    r"(?P<major>[0-9]{1,9})(?:\.(?P<fraction>[0-9]{1,2}))?(?:[ \t]+(?P<suffix>[A-Z]{3}))?",
    re.IGNORECASE | re.ASCII,
)
CURRENCY = re.compile(r"Currency[ \t]*:[ \t]*([A-Z]{3})", re.IGNORECASE | re.ASCII)
REFERENCE = re.compile(
    r"Payment[ \t]+reference[ \t]*:[ \t]*([A-Z0-9][A-Z0-9_-]{0,63})",
    re.IGNORECASE | re.ASCII,
)


ALTERNATE_LABELS = {
    "paid total": "Amount paid:",
    "payment currency": "Currency:",
    "transaction reference": "Payment reference:",
}
ALTERNATE_LABEL = re.compile(
    r"^(paid[ \t]+total|payment[ \t]+currency|transaction[ \t]+reference)[ \t]*:",
    re.IGNORECASE | re.ASCII,
)


def page_text(pdf: bytes) -> Iterator[str]:
    if len(pdf) > MAX_RECEIPT_BYTES:
        raise ReceiptLimitExceeded("The receipt exceeds 5 MB.")
    if not pdf.startswith(b"%PDF-"):
        raise InvalidReceipt("The receipt must be a valid PDF.")
    try:
        reader = PdfReader(BytesIO(pdf), strict=True)
        if reader.is_encrypted:
            raise InvalidReceipt("Encrypted receipts are unsupported.")
        page_count = len(reader.pages)
        if page_count > MAX_RECEIPT_PAGES:
            raise ReceiptLimitExceeded("The receipt exceeds 5 pages.")
        if page_count == 0:
            raise InvalidReceipt("The PDF must contain a page.")
        for page in reader.pages:
            text = page.extract_text()
            if len(text) > MAX_PAGE_CHARACTERS:
                raise ReceiptLimitExceeded("A PDF page exceeds the extraction limit.")
            yield text
    except LimitReachedError:
        raise ReceiptLimitExceeded("The PDF exceeds the parser limits.") from None
    except (
        PdfReadError,
        DependencyError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        RecursionError,
    ):
        raise InvalidReceipt("The receipt must be a valid PDF.") from None


def payment_line(excerpt: str) -> tuple[int | None, set[str], str | None]:
    if amount := AMOUNT.fullmatch(excerpt):
        codes = {code.upper() for code in (amount["prefix"], amount["suffix"]) if code}
        if len(codes) <= 1 and codes <= SUPPORTED_CURRENCIES:
            minor = int(amount["major"]) * 100 + int((amount["fraction"] or "").ljust(2, "0"))
            return minor, codes, None
        return None, codes, None
    if currency := CURRENCY.fullmatch(excerpt):
        return None, {currency[1].upper()}, None
    if reference := REFERENCE.fullmatch(excerpt):
        return None, set(), reference[1]
    return None, set(), None


def payment_values(line: str) -> dict[EvidenceField, set[int | str]]:
    if len(line) > MAX_EXCERPT_CHARACTERS:
        return {}
    if label := ALTERNATE_LABEL.match(line):
        normalized_label = " ".join(label[1].lower().split())
        line = ALTERNATE_LABELS[normalized_label] + line[label.end() :]
    amount, currencies, reference = payment_line(line)
    return {
        "amount_minor": set() if amount is None else {amount},
        "currency": set(currencies),
        "reference": set() if reference is None else {reference},
    }


def extract_pages(
    pages: Iterable[str],
    parse_line: Callable[[str], tuple[int | None, set[str], str | None]] = payment_line,
) -> Receipt:
    amounts: dict[int, Evidence] = {}
    currencies: dict[str, Evidence] = {}
    references: dict[str, Evidence] = {}
    readable = False
    for page, text in enumerate(pages, start=1):
        readable |= bool(text.strip())
        for line in text.splitlines():
            excerpt = line.strip(" \t")
            if len(excerpt) > MAX_EXCERPT_CHARACTERS:
                continue
            evidence = Evidence(page, excerpt)
            minor, codes, reference = parse_line(excerpt)
            if minor is not None:
                amounts.setdefault(minor, evidence)
            for code in codes:
                currencies.setdefault(code, evidence)
            if reference is not None:
                references.setdefault(reference, evidence)

    amount_minor = next(iter(amounts)) if len(amounts) == 1 else None
    currency_code = next(iter(currencies)) if len(currencies) == 1 else None
    currency_code = currency_code if currency_code in SUPPORTED_CURRENCIES else None
    reference_value = next(iter(references)) if len(references) == 1 else None
    evidence_by_field: dict[EvidenceField, Evidence] = {}
    if amount_minor is not None:
        evidence_by_field["amount_minor"] = amounts[amount_minor]
    if currency_code is not None:
        evidence_by_field["currency"] = currencies[currency_code]
    if reference_value is not None:
        evidence_by_field["reference"] = references[reference_value]
    return Receipt(amount_minor, currency_code, reference_value, evidence_by_field, readable)


def extract_receipt(pdf: bytes) -> Receipt:
    return extract_pages(page_text(pdf))
