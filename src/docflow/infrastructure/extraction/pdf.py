import re
from collections.abc import Iterator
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


def _page_text(pdf: bytes) -> Iterator[str]:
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


def extract_receipt(pdf: bytes) -> Receipt:
    amounts: dict[int, Evidence] = {}
    currencies: dict[str, Evidence] = {}
    references: dict[str, Evidence] = {}
    readable = False
    for page, text in enumerate(_page_text(pdf), start=1):
        readable |= bool(text.strip())
        for line in text.splitlines():
            excerpt = line.strip(" \t")
            if len(excerpt) > MAX_EXCERPT_CHARACTERS:
                continue
            evidence = Evidence(page, excerpt)
            if amount := AMOUNT.fullmatch(excerpt):
                codes = {code.upper() for code in (amount["prefix"], amount["suffix"]) if code}
                for code in codes:
                    currencies.setdefault(code, evidence)
                if len(codes) <= 1 and codes <= SUPPORTED_CURRENCIES:
                    minor = int(amount["major"]) * 100 + int(
                        (amount["fraction"] or "").ljust(2, "0")
                    )
                    amounts.setdefault(minor, evidence)
            elif currency := CURRENCY.fullmatch(excerpt):
                currencies.setdefault(currency[1].upper(), evidence)
            elif reference := REFERENCE.fullmatch(excerpt):
                references.setdefault(reference[1], evidence)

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
