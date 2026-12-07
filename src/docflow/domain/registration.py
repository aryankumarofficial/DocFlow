from dataclasses import dataclass
from typing import Literal

EvidenceField = Literal["amount_minor", "currency", "reference"]
FindingCode = Literal[
    "unreadable_document",
    "missing_field",
    "amount_mismatch",
    "currency_mismatch",
    "reused_reference",
    "ambiguous_payment_context",
    "extraction_fallback_failed",
]


@dataclass(frozen=True)
class Fee:
    workflow: str
    version: int
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class Evidence:
    page: int
    snippet: str


@dataclass(frozen=True)
class Receipt:
    amount_minor: int | None
    currency: str | None
    reference: str | None
    evidence: dict[EvidenceField, Evidence]
    readable: bool


@dataclass(frozen=True)
class Finding:
    code: FindingCode
    field: EvidenceField | None = None
    expected_minor: int | None = None
    observed_minor: int | None = None
    evidence: Evidence | None = None


def check_receipt(fee: Fee, receipt: Receipt) -> tuple[Finding, ...]:
    if not receipt.readable:
        return (Finding("unreadable_document"),)

    fields: tuple[EvidenceField, ...] = ("amount_minor", "currency", "reference")
    findings = [
        Finding("missing_field", field) for field in fields if getattr(receipt, field) is None
    ]
    if receipt.currency is not None and receipt.currency != fee.currency:
        findings.append(
            Finding("currency_mismatch", "currency", evidence=receipt.evidence["currency"])
        )
    elif (
        receipt.currency == fee.currency
        and receipt.amount_minor is not None
        and receipt.amount_minor != fee.amount_minor
    ):
        findings.append(
            Finding(
                "amount_mismatch",
                "amount_minor",
                fee.amount_minor,
                receipt.amount_minor,
                receipt.evidence["amount_minor"],
            )
        )
    return tuple(findings)
