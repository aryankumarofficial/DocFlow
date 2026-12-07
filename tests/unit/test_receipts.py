import pytest

from docflow.application.submissions import MAX_RECEIPT_BYTES, InvalidReceipt, ReceiptLimitExceeded
from docflow.domain.registration import Evidence, Fee, check_receipt
from docflow.infrastructure.extraction.pdf import extract_receipt
from tests.synthetic import MATCH, pdf_bytes


def test_extracts_exact_excerpts_from_correct_pages() -> None:
    receipt = extract_receipt(pdf_bytes(("Synthetic fixture",), MATCH))
    assert (receipt.amount_minor, receipt.currency, receipt.reference) == (49900, "INR", "000123")
    assert receipt.evidence == {
        "amount_minor": Evidence(2, MATCH[0]),
        "currency": Evidence(2, MATCH[0]),
        "reference": Evidence(2, MATCH[1]),
    }


@pytest.mark.parametrize(
    ("pages", "codes"),
    [
        (MATCH, []),
        (("Amount paid: INR 349.00", MATCH[1]), ["amount_mismatch"]),
        (("Currency: INR", MATCH[1]), ["missing_field"]),
        ((MATCH[0],), ["missing_field"]),
        (("Amount paid: USD 499.00", MATCH[1]), ["currency_mismatch"]),
        (("Amount paid: 499.00", MATCH[1]), ["missing_field"]),
    ],
)
def test_receipt_checks(pages: tuple[str, ...], codes: list[str]) -> None:
    receipt = extract_receipt(pdf_bytes(pages))
    assert [
        c.code for c in check_receipt(Fee("training_registration_v1", 1, 49900, "INR"), receipt)
    ] == codes


def test_unknown_and_ambiguous_values_stay_null() -> None:
    receipt = extract_receipt(
        pdf_bytes(
            (
                "Amount paid: JPY 499",
                "Payment reference: 000123",
                "Payment reference: 000456",
            )
        )
    )
    assert (receipt.amount_minor, receipt.currency, receipt.reference) == (None, None, None)
    assert receipt.evidence == {}


def test_valid_image_only_pdf_yields_unreadable() -> None:
    result = extract_receipt(pdf_bytes(image_only=True))
    assert result.evidence == {}
    assert not result.readable
    assert (result.amount_minor, result.currency, result.reference) == (None, None, None)
    assert [
        c.code for c in check_receipt(Fee("training_registration_v1", 1, 49900, "INR"), result)
    ] == ["unreadable_document"]


@pytest.mark.parametrize("data", [b"hello", b"%PDF-1.4\ntruncated"])
def test_invalid_pdf(data: bytes) -> None:
    with pytest.raises(InvalidReceipt):
        extract_receipt(data)


@pytest.mark.parametrize("data", [b"x" * (MAX_RECEIPT_BYTES + 1), pdf_bytes(*([MATCH] * 6))])
def test_adapter_enforces_upload_limits(data: bytes) -> None:
    with pytest.raises(ReceiptLimitExceeded):
        extract_receipt(data)
