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

    def by_key(self, key: str) -> SavedAttempt: ...

    def resolve_fee(self, registration: Registration) -> Fee | None: ...

    def save(self, result: Result) -> None: ...

    def by_id(self, submission_id: UUID) -> Result | None: ...


@dataclass(frozen=True)
class Intake:
    transaction: Callable[[], AbstractContextManager[Transaction]]
    extract: Callable[[bytes], Receipt]
    extractor_version: int

    def submit(self, registration: Registration, key: str, pdf: bytes) -> tuple[Result, bool]:
        fields = json.dumps(
            [
                registration.external_registration_id,
                registration.event_id,
                registration.ticket_category,
            ],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        fingerprint = hashlib.sha256(fields.encode("ascii") + b"\x00" + pdf).hexdigest()

        with self.transaction() as store:
            submission_id = store.claim(registration, key, fingerprint)
            if submission_id is None:
                previous = store.by_key(key)
                if previous.fingerprint != fingerprint:
                    raise IdempotencyConflict
                return previous.result, False

            fee = store.resolve_fee(registration)
            if fee is None:
                raise UnknownFee
            receipt = self.extract(pdf)
            findings = check_receipt(fee, receipt)
            outcome = "needs_review" if findings else "checks_passed"
            result = Result(
                submission_id, registration, fee, receipt, findings, outcome, self.extractor_version
            )
            store.save(result)
        return result, True

    def read(self, submission_id: UUID) -> Result:
        with self.transaction() as store:
            result = store.by_id(submission_id)
        if result is None:
            raise SubmissionNotFound
        return result
