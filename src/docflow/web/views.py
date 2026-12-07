from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from docflow.application.submissions import Registration, Result
from docflow.domain.registration import Evidence, EvidenceField, Finding


@dataclass(frozen=True)
class ObservedFields:
    amount_minor: int | None
    currency: str | None
    reference: str | None
    paid_on: None = None


@dataclass(frozen=True)
class SubmissionView:
    id: UUID
    registration: Registration
    workflow: str
    config_version: int
    expected_minor: int
    expected_currency: str
    result: str
    review_state: str
    fields: ObservedFields
    evidence: dict[EvidenceField, Evidence]
    checks: tuple[Finding, ...]

    @classmethod
    def from_result(cls, result: Result) -> SubmissionView:
        return cls(
            result.id,
            result.registration,
            result.fee.workflow,
            result.fee.version,
            result.fee.amount_minor,
            result.fee.currency,
            result.outcome,
            "pending",
            ObservedFields(
                result.receipt.amount_minor, result.receipt.currency, result.receipt.reference
            ),
            result.receipt.evidence,
            result.findings,
        )
