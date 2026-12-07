"""Frozen M3.1 synthetic inputs and human-authored text-layer ground truth."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from docflow.domain.registration import Evidence, EvidenceField, Fee
from tests.synthetic import pdf_bytes

DATASET_VERSION = "m3.1-v1"
DATASET_SHA256 = "cbebaf9ab0a992207b6670094d3d6872f584a8622d5b13054cbfe0a83f97fb8f"
FIELDS: tuple[EvidenceField, ...] = ("amount_minor", "currency", "reference")
FEE = Fee("training_registration_v1", 1, 49900, "INR")
SPLITS = {
    "development": ("portal-receipt", "raster-receipt"),
    "held-out": ("billing-statement",),
}
ASSETS = Path(__file__).with_name("assets")


@dataclass(frozen=True)
class GroundTruth:
    amount_minor: int | None
    currency: str | None
    reference: str | None
    evidence: dict[EvidenceField, tuple[Evidence, ...]]
    readable: bool


@dataclass(frozen=True)
class Case:
    id: str
    family: str
    pages: tuple[tuple[str, ...], ...]
    expected: GroundTruth
    findings: tuple[str, ...]
    raster: str | None = None

    def pdf(self) -> bytes:
        if self.raster is not None:
            return pdf_bytes(raster_pbm=(ASSETS / self.raster).read_bytes())
        return pdf_bytes(*self.pages)

    def label(self, pdf: bytes) -> dict[str, object]:
        return {
            "id": self.id,
            "family": self.family,
            "split": next(split for split, families in SPLITS.items() if self.family in families),
            "filename": f"{self.id}.pdf",
            "pdf_sha256": sha256(pdf).hexdigest(),
            "fields": {field: getattr(self.expected, field) for field in FIELDS},
            "evidence": {
                field: [asdict(span) for span in self.expected.evidence[field]]
                if field in self.expected.evidence
                else None
                for field in FIELDS
            },
            "text_readable": self.expected.readable,
            "expected_outcome": "needs_review" if self.findings else "checks_passed",
            "expected_findings": self.findings,
        }


def labels(
    amount: tuple[int, Evidence, *tuple[Evidence, ...]] | None = None,
    currency: tuple[str, Evidence, *tuple[Evidence, ...]] | None = None,
    reference: tuple[str, Evidence, *tuple[Evidence, ...]] | None = None,
    *,
    readable: bool = True,
) -> GroundTruth:
    evidence: dict[EvidenceField, tuple[Evidence, ...]] = {}
    for field, label in zip(FIELDS, (amount, currency, reference), strict=True):
        if label is not None:
            evidence[field] = label[1:]
    return GroundTruth(
        amount[0] if amount else None,
        currency[0] if currency else None,
        reference[0] if reference else None,
        evidence,
        readable,
    )


def portal(case_id: str, lines: tuple[str, ...], expected: GroundTruth, *findings: str) -> Case:
    return Case(
        f"portal-{case_id}",
        "portal-receipt",
        (("SYNTHETIC CHECKOUT PORTAL", "Payment record", *lines, "End of receipt"),),
        expected,
        findings,
    )


def statement(
    case_id: str,
    summary: tuple[str, ...],
    ledger: tuple[str, ...],
    expected: GroundTruth,
    *findings: str,
) -> Case:
    return Case(
        f"statement-{case_id}",
        "billing-statement",
        (
            ("SYNTHETIC MONTHLY BILLING STATEMENT", "", "ACCOUNT SUMMARY", *summary),
            ("PAYMENT LEDGER / continued", "", *ledger, "", "End of statement"),
        ),
        expected,
        findings,
    )


CASES = (
    portal(
        "match-with-decoys",
        (
            "Amount due: 499.00",
            "Amount paid: INR 499.00",
            "Order ID: 000701",
            "Payment reference: 000701",
        ),
        labels(
            (49900, Evidence(1, "Amount paid: INR 499.00")),
            ("INR", Evidence(1, "Amount paid: INR 499.00")),
            ("000701", Evidence(1, "Payment reference: 000701")),
        ),
    ),
    portal(
        "short-payment",
        ("Amount due: INR 499.00", "Amount paid: 349.5 INR", "Payment reference: PORT-702"),
        labels(
            (34950, Evidence(1, "Amount paid: 349.5 INR")),
            ("INR", Evidence(1, "Amount paid: 349.5 INR")),
            ("PORT-702", Evidence(1, "Payment reference: PORT-702")),
        ),
        "amount_mismatch/amount_minor",
    ),
    portal(
        "order-only",
        ("Amount paid: INR 499.00", "Order ID: 000703"),
        labels(
            (49900, Evidence(1, "Amount paid: INR 499.00")),
            ("INR", Evidence(1, "Amount paid: INR 499.00")),
        ),
        "missing_field/reference",
    ),
    portal(
        "due-only",
        ("Amount due: 499.00", "Currency: INR", "Order ID: PORT-704"),
        labels(currency=("INR", Evidence(1, "Currency: INR"))),
        "missing_field/amount_minor",
        "missing_field/reference",
    ),
    portal(
        "usd-payment",
        ("Amount paid: USD 42.50", "Payment reference: PORT-705"),
        labels(
            (4250, Evidence(1, "Amount paid: USD 42.50")),
            ("USD", Evidence(1, "Amount paid: USD 42.50")),
            ("PORT-705", Evidence(1, "Payment reference: PORT-705")),
        ),
        "currency_mismatch/currency",
    ),
    portal(
        "conflicting-payment-values",
        (
            "Amount paid: INR 499.00",
            "Amount paid: INR 399.00",
            "Payment reference: PORT-706",
            "Payment reference: PORT-707",
        ),
        labels(
            currency=(
                "INR",
                Evidence(1, "Amount paid: INR 499.00"),
                Evidence(1, "Amount paid: INR 399.00"),
            )
        ),
        "missing_field/amount_minor",
        "missing_field/reference",
    ),
    portal(
        "currency-missing",
        ("Amount paid: 499", "Payment reference: PORT-708"),
        labels(
            (49900, Evidence(1, "Amount paid: 499")),
            reference=("PORT-708", Evidence(1, "Payment reference: PORT-708")),
        ),
        "missing_field/currency",
    ),
    portal(
        "currency-conflict",
        ("Currency: INR", "Currency: USD", "Amount paid: 499.00", "Payment reference: PORT-709"),
        labels(
            (49900, Evidence(1, "Amount paid: 499.00")),
            reference=("PORT-709", Evidence(1, "Payment reference: PORT-709")),
        ),
        "missing_field/currency",
    ),
    Case(
        "scan-inr",
        "raster-receipt",
        (),
        labels(readable=False),
        ("unreadable_document",),
        "scan-01.pbm",
    ),
    Case(
        "scan-usd",
        "raster-receipt",
        (),
        labels(readable=False),
        ("unreadable_document",),
        "scan-02.pbm",
    ),
    statement(
        "settled",
        ("Amount due: INR 599.00", "Order ID: STMT-801"),
        ("Payment posted | INR 499.00", "Bank transaction ID | 000801"),
        labels(
            (49900, Evidence(2, "Payment posted | INR 499.00")),
            ("INR", Evidence(2, "Payment posted | INR 499.00")),
            ("000801", Evidence(2, "Bank transaction ID | 000801")),
        ),
    ),
    statement(
        "short-payment",
        ("Amount due: INR 499.00", "Order ID: STMT-802"),
        ("Amount paid: INR 349.00", "Bank transaction ID | 000802"),
        labels(
            (34900, Evidence(2, "Amount paid: INR 349.00")),
            ("INR", Evidence(2, "Amount paid: INR 349.00")),
            ("000802", Evidence(2, "Bank transaction ID | 000802")),
        ),
        "amount_mismatch/amount_minor",
    ),
    statement(
        "eur-payment",
        ("Billing period: October", "Order ID: STMT-803"),
        ("Payment posted | EUR 45.75", "Payment reference: 000803"),
        labels(
            (4575, Evidence(2, "Payment posted | EUR 45.75")),
            ("EUR", Evidence(2, "Payment posted | EUR 45.75")),
            ("000803", Evidence(2, "Payment reference: 000803")),
        ),
        "currency_mismatch/currency",
    ),
    statement(
        "no-payment-record",
        ("Amount due: 499.00", "Order ID: 000804"),
        ("Payment currency | INR", "No payment posted"),
        labels(currency=("INR", Evidence(2, "Payment currency | INR"))),
        "missing_field/amount_minor",
        "missing_field/reference",
    ),
    statement(
        "multiple-records",
        ("Amount due: INR 499.00", "Order ID: STMT-805"),
        (
            "Amount paid: INR 499.00",
            "Payment reference: 000805",
            "Payment posted | INR 399.00",
            "Bank transaction ID | 000806",
        ),
        labels(
            currency=(
                "INR",
                Evidence(2, "Amount paid: INR 499.00"),
                Evidence(2, "Payment posted | INR 399.00"),
            )
        ),
        "missing_field/amount_minor",
        "missing_field/reference",
    ),
    statement(
        "historical-record",
        ("Previous period (historical)", "Amount paid: INR 499.00", "Payment reference: 000807"),
        ("Current period", "Payment posted | INR 349.00", "Bank transaction ID | 000808"),
        labels(
            (34900, Evidence(2, "Payment posted | INR 349.00")),
            ("INR", Evidence(2, "Payment posted | INR 349.00")),
            ("000808", Evidence(2, "Bank transaction ID | 000808")),
        ),
        "amount_mismatch/amount_minor",
    ),
    statement(
        "label-value-table",
        ("Amount due: INR 599.00", "Order ID: STMT-809"),
        ("Amount paid", "499.00", "Currency: INR", "Payment reference", "000809"),
        labels(
            (49900, Evidence(2, "Amount paid\n499.00")),
            ("INR", Evidence(2, "Currency: INR")),
            ("000809", Evidence(2, "Payment reference\n000809")),
        ),
    ),
    statement(
        "standard-ledger",
        ("Amount due: INR 599.00", "Order ID: STMT-810"),
        ("Amount paid: INR 499.00", "Payment reference: 000810"),
        labels(
            (49900, Evidence(2, "Amount paid: INR 499.00")),
            ("INR", Evidence(2, "Amount paid: INR 499.00")),
            ("000810", Evidence(2, "Payment reference: 000810")),
        ),
    ),
)
