from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from docflow.application.reviews import (
    OUTCOMES,
    CheckResult,
    Decision,
    InboxCursor,
    InboxItem,
    ReplacementLink,
    Reviewer,
    ReviewEvent,
    ReviewPosition,
    ReviewState,
)
from docflow.infrastructure.db.submissions import (
    PostgresTransaction,
    checks,
    extractions,
    replacement_links,
    submissions,
)

history = sa.table(
    "review_history",
    sa.column("submission_id", sa.Uuid()),
    sa.column("revision"),
    sa.column("actor"),
    sa.column("prior_state"),
    sa.column("state"),
    sa.column("decision"),
    sa.column("note"),
    sa.column("decided_at", sa.DateTime(timezone=True)),
)


@dataclass(frozen=True)
class PostgresReviews:
    engine: Engine

    @contextmanager
    def transaction(self, workspace_id: str) -> Iterator[PostgresReviewTransaction]:
        with self.engine.begin() as connection:
            yield PostgresReviewTransaction(connection, workspace_id)


@dataclass(frozen=True)
class PostgresReviewTransaction(PostgresTransaction):
    def inbox(
        self,
        result: CheckResult | None,
        state: ReviewState | None,
        cursor: InboxCursor | None,
        limit: int,
    ) -> tuple[InboxItem, ...]:
        findings_count = (
            sa.select(sa.func.count())
            .where(checks.c.submission_id == submissions.c.id)
            .correlate(submissions)
            .scalar_subquery()
        )
        query = (
            sa.select(
                submissions.c.id,
                submissions.c.created_at,
                submissions.c.external_registration_id,
                submissions.c.event_id,
                extractions.c.result,
                findings_count.label("findings_count"),
                submissions.c.review_state,
            )
            .join(extractions, extractions.c.submission_id == submissions.c.id)
            .where(submissions.c.workspace_id == self.workspace_id)
            .order_by(submissions.c.created_at.desc(), submissions.c.id.desc())
            .limit(limit)
        )
        if result is not None:
            query = query.where(extractions.c.result == result)
        if state is not None:
            query = query.where(submissions.c.review_state == state)
        if cursor is not None:
            query = query.where(
                sa.tuple_(submissions.c.created_at, submissions.c.id)
                < sa.tuple_(sa.literal(cursor.created_at), sa.literal(cursor.id))
            )
        return tuple(InboxItem(**row) for row in self.connection.execute(query).mappings())

    def position(self, submission_id: UUID, *, lock: bool = False) -> ReviewPosition | None:
        query = sa.select(submissions.c.review_state, submissions.c.review_revision).where(
            submissions.c.id == submission_id, submissions.c.workspace_id == self.workspace_id
        )
        if lock:
            query = query.with_for_update()
        row = self.connection.execute(query).one_or_none()
        return ReviewPosition(*row) if row is not None else None

    def replacement_links(self, submission_id: UUID) -> tuple[ReplacementLink, ...]:
        links = replacement_links.c
        query = (
            sa.select(links.original_id, links.request_revision, links.replacement_id)
            .where(
                links.workspace_id == self.workspace_id,
                sa.or_(links.original_id == submission_id, links.replacement_id == submission_id),
            )
            .order_by(links.request_revision.desc())
        )
        return tuple(ReplacementLink(*row) for row in self.connection.execute(query))

    def link_replacement(self, link: ReplacementLink) -> None:
        self.connection.execute(
            sa.insert(replacement_links).values(
                workspace_id=self.workspace_id,
                original_id=link.original_id,
                request_revision=link.request_revision,
                replacement_id=link.replacement_id,
            )
        )

    def history(self, submission_id: UUID, through_revision: int) -> tuple[ReviewEvent, ...]:
        # A concurrent decision may commit after position() under READ COMMITTED.
        query = (
            sa.select(
                history.c.revision,
                history.c.actor,
                history.c.prior_state,
                history.c.state,
                history.c.decision,
                history.c.note,
                history.c.decided_at,
            )
            .join(submissions, submissions.c.id == history.c.submission_id)
            .where(
                submissions.c.workspace_id == self.workspace_id,
                history.c.submission_id == submission_id,
                history.c.revision <= through_revision,
            )
            .order_by(history.c.revision.desc())
        )
        return tuple(ReviewEvent(**row) for row in self.connection.execute(query).mappings())

    def record(
        self,
        submission_id: UUID,
        reviewer: Reviewer,
        prior: ReviewPosition,
        decision: Decision,
        note: str | None,
    ) -> ReviewEvent:
        revision = prior.revision + 1
        state = OUTCOMES[decision]
        self.connection.execute(
            sa.update(submissions)
            .where(
                submissions.c.id == submission_id, submissions.c.workspace_id == self.workspace_id
            )
            .values(review_state=state, review_revision=revision)
        )
        decided_at = self.connection.execute(
            sa.insert(history)
            .values(
                submission_id=submission_id,
                revision=revision,
                actor=reviewer.actor,
                prior_state=prior.state,
                state=state,
                decision=decision,
                note=note,
                decided_at=sa.func.clock_timestamp(),
            )
            .returning(history.c.decided_at)
        ).scalar_one()
        return ReviewEvent(revision, reviewer.actor, prior.state, state, decision, note, decided_at)
