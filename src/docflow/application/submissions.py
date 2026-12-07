import hashlib
import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from docflow.domain.registration import Fee, Finding, Receipt, check_receipt

WORKFLOW = "training_registration_v1"
MAX_RECEIPT_BYTES = 5_000_000
MAX_RECEIPT_PAGES = 5


class InvalidReceipt(Exception):
    """The receipt could not be parsed as a supported PDF."""


class ReceiptLimitExceeded(Exception):
    """The receipt exceeded an intake or extraction limit."""


class IdempotencyConflict(Exception):
    pass


class UnknownFee(Exception):
    pass


class SubmissionNotFound(Exception):
    pass


@dataclass(frozen=True)
class Registration:
    external_registration_id: str
    event_id: str
    ticket_category: str


@dataclass(frozen=True)
class Result:
    id: UUID
    registration: Registration
    fee: Fee
    receipt: Receipt
    findings: tuple[Finding, ...]

    outcome: str
    extractor_version: int


@dataclass(frozen=True)
class SavedAttempt:
    fingerprint: str
    result: Result


class Transaction(Protocol):
    def claim(self, registration: Registration, key: str, fingerprint: str) -> UUID | None: ...

    def by_key(self, key: str) -> SavedAttempt | None: ...

    def resolve_fee(self, registration: Registration) -> Fee | None: ...

    def claim_reference(
        self, provider_namespace: str, reference: str, external_registration_id: str
    ) -> bool:
        """Return whether the current registration owns the reference."""

    def save(self, result: Result) -> None: ...

    def by_id(
        self, submission_id: UUID, *, include_replacements: bool = False
    ) -> Result | None: ...


def fingerprint_for(fields: list[str | int], pdf: bytes) -> str:
    encoded = json.dumps(fields, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded + b"\x00" + pdf).hexdigest()


def replay(store: Transaction, key: str, fingerprint: str) -> Result | None:
    previous = store.by_key(key)
    if previous is None:
        return None
    if previous.fingerprint != fingerprint:
        raise IdempotencyConflict
    return previous.result


@dataclass(frozen=True)
class ReceiptExtraction:
    receipt: Receipt
    findings: tuple[Finding, ...] = ()


@dataclass(frozen=True)
class ReceiptChecks:
    extract: Callable[[bytes], Receipt]
    extractor_version: int
    provider_namespace: str
    extract_with_fallback: Callable[[bytes], ReceiptExtraction] | None = None

    def check_and_save(
        self,
        store: Transaction,
        submission_id: UUID,
        registration: Registration,
        fee: Fee,
        pdf: bytes,
    ) -> Result:
        extraction = (
            self.extract_with_fallback(pdf)
            if self.extract_with_fallback is not None
            else ReceiptExtraction(self.extract(pdf))
        )
        receipt = extraction.receipt
        findings = check_receipt(fee, receipt) + extraction.findings
        if receipt.reference is not None and not store.claim_reference(
            self.provider_namespace, receipt.reference, registration.external_registration_id
        ):
            findings += (
                Finding("reused_reference", "reference", evidence=receipt.evidence["reference"]),
            )
        outcome = "needs_review" if findings else "checks_passed"
        result = Result(
            submission_id, registration, fee, receipt, findings, outcome, self.extractor_version
        )
        store.save(result)
        return result


@dataclass(frozen=True)
class Intake:
    transaction: Callable[[], AbstractContextManager[Transaction]]
    checks: ReceiptChecks

    def submit(self, registration: Registration, key: str, pdf: bytes) -> tuple[Result, bool]:
        fingerprint = fingerprint_for(
            [
                registration.external_registration_id,
                registration.event_id,
                registration.ticket_category,
            ],
            pdf,
        )
        with self.transaction() as store:
            submission_id = store.claim(registration, key, fingerprint)
            if submission_id is None:
                previous = replay(store, key, fingerprint)
                assert previous is not None
                return previous, False

            fee = store.resolve_fee(registration)
            if fee is None:
                raise UnknownFee
            return self.checks.check_and_save(store, submission_id, registration, fee, pdf), True

    def read(self, submission_id: UUID) -> Result:
        with self.transaction() as store:
            result = store.by_id(submission_id)
        if result is None:
            raise SubmissionNotFound
        return result
