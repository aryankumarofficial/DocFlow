"""Synthetic development layouts outside the frozen evaluation corpus."""

from tests.synthetic import pdf_bytes

PAID = "Amount paid: INR 499.00"
REFERENCE = "Payment reference: 000DevA"
HISTORICAL = ("Past transactions", "Amount paid: INR 125.50", "Payment reference: 000OldA")


def competing_row(reference: str = REFERENCE) -> bytes:
    return pdf_bytes(
        ("Workshop counter receipt", PAID, reference, "Card | INR 240.50 | 000DevB"),
    )


def current_with_history(reference: str = REFERENCE) -> bytes:
    return pdf_bytes(HISTORICAL, ("Current transaction", PAID, reference))


COMPETING_ROW = competing_row()
SPLIT_RECORDS = pdf_bytes(
    ("Payment record A", PAID),
    ("Payment record B", REFERENCE),
)
HISTORICAL_ONLY = pdf_bytes(("Prior payment records", PAID, REFERENCE))
INCOMPLETE_CURRENT = pdf_bytes(
    ("Previous billing period", PAID, REFERENCE),
    ("Current payment", "Amount paid: INR 299.00"),
)
CURRENT_WITH_HISTORY = current_with_history()
HISTORY_AFTER_CURRENT = pdf_bytes(("Current payment", PAID, REFERENCE), HISTORICAL)
CLEAN = pdf_bytes(
    ("Workshop receipt", "Registration fee: INR 499.00"),
    ("Amount paid: 499.00", "Currency: INR", REFERENCE),
)


def competing_entries(token: str = "000DeskA", *, incomplete: bool = False) -> bytes:
    second_entry = (
        ("Settlement memo pending",)
        if incomplete
        else ("Remittance credit [USD 19.75]", "Clearing key [000DeskB]")
    )
    return pdf_bytes(
        ("Deposit listing", "Entry Alder / Candidate", PAID, f"Payment reference: {token}"),
        ("Entry Birch / Candidate", *second_entry),
    )


def short_with_superseded_copy(token: str = "000DeskC", *, amount: str = "278.25") -> bytes:
    return pdf_bytes(
        ("Superseded copy / ledger export", PAID, f"Payment reference: OLD-{token}"),
        (
            "Entry overview / page 2 of 2",
            "Entry Cedar / Applied",
            f"Amount received [INR {amount}]  Transfer trace [{token}]",
        ),
    )


def explicit_current_panel(token: str = "000DeskD") -> bytes:
    return pdf_bytes(
        ("Current transaction / payment panel", "Received funds [INR 499.00]"),
        (
            f"Payment trace [{token}]",
            "---",
            "Retained copy / previous export (superseded)",
            "Amount paid: INR 239.75",
            f"Payment reference: OLD-{token}",
        ),
    )
