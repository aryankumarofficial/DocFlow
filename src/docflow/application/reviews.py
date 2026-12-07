from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from docflow.application.submissions import Result, SubmissionNotFound

CheckResult = Literal["checks_passed", "needs_review"]
ReviewState = Literal["pending", "approved", "rejected", "replacement_requested"]
Decision = Literal["approve", "reject", "request_replacement"]
OUTCOMES: dict[Decision, ReviewState] = {
    "approve": "approved",
    "reject": "rejected",
    "request_replacement": "replacement_requested",
}
MAX_NOTE_LENGTH = 2000


class ReviewConflict(Exception):
    pass


class InvalidNote(Exception):
    pass


@dataclass(frozen=True)
class Reviewer:
    workspace_id: str
    actor: str


@dataclass(frozen=True)
class ReviewPosition:
    state: ReviewState
    revision: int


@dataclass(frozen=True)
class ReviewEvent:
    revision: int
    actor: str
    prior_state: ReviewState
    state: ReviewState
    decision: Decision
    note: str | None
    decided_at: datetime


@dataclass(frozen=True)
class InboxCursor:
    created_at: datetime
    id: UUID


@dataclass(frozen=True)
class InboxItem:
    id: UUID
    created_at: datetime
    external_registration_id: str
    event_id: str
    result: CheckResult
    findings_count: int
    review_state: ReviewState


@dataclass(frozen=True)
class ReviewDetail:
    result: Result
    position: ReviewPosition
    history: tuple[ReviewEvent, ...]


class ReviewTransaction(Protocol):
    def inbox(
        self,
        result: CheckResult | None,
        state: ReviewState | None,
        cursor: InboxCursor | None,
        limit: int,
    ) -> tuple[InboxItem, ...]: ...

    def position(self, submission_id: UUID, *, lock: bool = False) -> ReviewPosition | None: ...

    def saved_result(self, submission_id: UUID) -> Result | None: ...

    def history(self, submission_id: UUID, through_revision: int) -> tuple[ReviewEvent, ...]: ...

    def record(
        self,
        submission_id: UUID,
        reviewer: Reviewer,
        prior: ReviewPosition,
        decision: Decision,
        note: str | None,
    ) -> ReviewEvent: ...


@dataclass(frozen=True)
class Reviews:
    transaction: Callable[[str], AbstractContextManager[ReviewTransaction]]

    def inbox(
        self,
        reviewer: Reviewer,
        result: CheckResult | None,
        state: ReviewState | None,
        cursor: InboxCursor | None,
        limit: int,
    ) -> tuple[InboxItem, ...]:
        with self.transaction(reviewer.workspace_id) as store:
            return store.inbox(result, state, cursor, limit)

    def detail(self, reviewer: Reviewer, submission_id: UUID) -> ReviewDetail:
        with self.transaction(reviewer.workspace_id) as store:
            position = store.position(submission_id)
            if position is None:
                raise SubmissionNotFound
            result = store.saved_result(submission_id)
            if result is None:
                raise SubmissionNotFound
            return ReviewDetail(result, position, store.history(submission_id, position.revision))

    def decide(
        self,
        reviewer: Reviewer,
        submission_id: UUID,
        decision: Decision,
        note: str | None,
        expected_revision: int,
    ) -> ReviewEvent:
        note = (note.strip() or None) if note is not None else None
        if note is None and decision != "approve":
            raise InvalidNote("Enter a note for rejection or a replacement request.")
        if note is not None and (len(note) > MAX_NOTE_LENGTH or "\x00" in note):
            raise InvalidNote("Enter a valid note of at most 2,000 characters.")

        with self.transaction(reviewer.workspace_id) as store:
            prior = store.position(submission_id, lock=True)
            if prior is None:
                raise SubmissionNotFound
            if prior.revision != expected_revision:
                raise ReviewConflict
            return store.record(submission_id, reviewer, prior, decision, note)
