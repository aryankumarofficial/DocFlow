from unittest.mock import AsyncMock

import pytest

from docflow.domain.registration import Evidence, Fee, check_receipt
from docflow.infrastructure.extraction.current_payment import extract_current_receipt
from docflow.infrastructure.extraction.fallback import ExtractionProvider, ReceiptFallback
from tests.current_payment_fixtures import (
    CLEAN,
    COMPETING_ROW,
    CURRENT_WITH_HISTORY,
    HISTORICAL_ONLY,
    HISTORY_AFTER_CURRENT,
    INCOMPLETE_CURRENT,
    PAID,
    REFERENCE,
    SPLIT_RECORDS,
    competing_entries,
    explicit_current_panel,
    short_with_superseded_copy,
)
from tests.synthetic import pdf_bytes

FEE = Fee("training_registration_v1", 1, 49900, "INR")


@pytest.mark.parametrize(
    "pdf",
    [
        COMPETING_ROW,
        competing_entries(),
        competing_entries(incomplete=True),
        pdf_bytes((PAID, REFERENCE), ("Remittance credit [USD 19.75]",)),
        pdf_bytes(("Current payment", PAID, REFERENCE), ("Current payment", "Details pending")),
        pdf_bytes(("Current payment", PAID, "Amount received [INR 250.00]", REFERENCE)),
        SPLIT_RECORDS,
        HISTORICAL_ONLY,
        pdf_bytes((PAID, "---", REFERENCE)),
        pdf_bytes(("Current payment | EUR 20.00 | 000Row", PAID, REFERENCE)),
        pdf_bytes(("Current payment", PAID, REFERENCE), ("Current payment", PAID, REFERENCE)),
        pdf_bytes(("Amount paid: INR 499.00", REFERENCE, "Paid total: INR 280.00")),
    ],
    ids=[
        "competing-row",
        "competing-entry-with-unfamiliar-labels",
        "competing-entry-without-fields",
        "unheaded-unfamiliar-payment",
        "competing-current-heading-without-fields",
        "supported-labels-disagree-in-current-record",
        "split-across-records",
        "only-historical",
        "separated-blocks",
        "current-heading-on-competing-row",
        "same-values-in-two-records",
        "competing-alternate-label",
    ],
)
def test_ambiguous_record_has_no_values_or_claimable_reference(pdf: bytes) -> None:
    required = extract_current_receipt(pdf)
    assert [item.code for item in required.findings] == ["ambiguous_payment_context"]
    assert (
        required.receipt.amount_minor,
        required.receipt.currency,
        required.receipt.reference,
    ) == (
        None,
        None,
        None,
    )
    assert required.receipt.evidence == {}
    provider = AsyncMock(spec=ExtractionProvider)
    assert ReceiptFallback(provider)(pdf) == required
    provider.extract.assert_not_awaited()


@pytest.mark.parametrize(
    ("pdf", "page", "amount", "currency"),
    [
        (CLEAN, 2, "Amount paid: 499.00", "Currency: INR"),
        (CURRENT_WITH_HISTORY, 2, PAID, PAID),
        (HISTORY_AFTER_CURRENT, 1, PAID, PAID),
    ],
    ids=["clean-cover-page", "history-before-current", "history-after-current"],
)
def test_uses_exact_evidence_from_same_current_record(
    pdf: bytes, page: int, amount: str, currency: str
) -> None:
    result = extract_current_receipt(pdf)
    assert result.findings == check_receipt(FEE, result.receipt) == ()
    assert result.receipt.reference == "000DevA"
    assert result.receipt.evidence == {
        "amount_minor": Evidence(page, amount),
        "currency": Evidence(page, currency),
        "reference": Evidence(page, REFERENCE),
    }


def test_partial_current_record_does_not_borrow_historical_reference() -> None:
    result = extract_current_receipt(INCOMPLETE_CURRENT)
    assert not result.findings
    assert result.receipt.reference is None
    assert result.receipt.amount_minor == 29900
    assert result.receipt.evidence["amount_minor"] == Evidence(2, "Amount paid: INR 299.00")
    assert [(item.code, item.field) for item in check_receipt(FEE, result.receipt)] == [
        ("missing_field", "reference"),
        ("amount_mismatch", "amount_minor"),
    ]


def test_opt_in_can_recover_only_from_the_selected_current_record() -> None:
    provider = AsyncMock(spec=ExtractionProvider)
    historical_reference = "Transaction reference: 000Archived"
    current_reference = "Transaction reference: 000Recovered"
    pdf = pdf_bytes(
        ("Prior payment", PAID, historical_reference),
        ("Current payment", PAID, current_reference),
    )
    response = {"amount_minor": None, "currency": None}
    provider.extract.return_value = response | {
        "reference": {
            "value": "000Archived",
            "evidence": {"page": 1, "snippet": historical_reference},
        }
    }
    result = ReceiptFallback(provider)(pdf)
    assert result.receipt.reference is None
    provider.extract.assert_awaited_once()
    pages, _ = provider.extract.await_args.args
    assert not pages[0].text.strip()
    assert current_reference in pages[1].text

    provider.extract.return_value = response | {
        "reference": {
            "value": "000Recovered",
            "evidence": {"page": 2, "snippet": current_reference},
        }
    }
    recovered = ReceiptFallback(provider)(pdf)
    assert recovered.findings == check_receipt(FEE, recovered.receipt) == ()
    assert recovered.receipt.evidence["reference"] == Evidence(2, current_reference)


def test_explicit_current_panel_uses_original_lines_across_pages() -> None:
    result = extract_current_receipt(explicit_current_panel())
    assert result.findings == check_receipt(FEE, result.receipt) == ()
    assert result.receipt.reference == "000DeskD"
    assert result.receipt.evidence == {
        "amount_minor": Evidence(1, "Received funds [INR 499.00]"),
        "currency": Evidence(1, "Received funds [INR 499.00]"),
        "reference": Evidence(2, "Payment trace [000DeskD]"),
    }


def test_short_applied_entry_uses_shared_line_for_each_field() -> None:
    result = extract_current_receipt(short_with_superseded_copy())
    assert not result.findings
    assert result.receipt.amount_minor == 27825
    assert result.receipt.reference == "000DeskC"
    evidence = Evidence(2, "Amount received [INR 278.25]  Transfer trace [000DeskC]")
    assert result.receipt.evidence == dict.fromkeys(
        ("amount_minor", "currency", "reference"), evidence
    )
    assert [(item.code, item.field) for item in check_receipt(FEE, result.receipt)] == [
        ("amount_mismatch", "amount_minor"),
    ]


def test_bracketed_values_require_a_current_heading_and_supported_labels() -> None:
    unmarked = extract_current_receipt(
        pdf_bytes(("Amount received [INR 499.00]", "Transfer trace [000DeskE]"))
    )
    unsupported = extract_current_receipt(
        pdf_bytes(("Current payment", "Total due [INR 499.00]", "Order number [000DeskE]"))
    )
    for result in (unmarked, unsupported):
        assert result.receipt.readable
        assert result.receipt.evidence == {}
        assert result.receipt.amount_minor is None
        assert result.receipt.currency is None
        assert result.receipt.reference is None
