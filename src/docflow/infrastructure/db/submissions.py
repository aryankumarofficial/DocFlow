from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.engine import Connection, Engine, RowMapping

from docflow.application.submissions import WORKFLOW, Registration, Result, SavedAttempt
from docflow.domain.registration import Evidence, Fee, Finding, Receipt

configs = sa.table(
    "workflow_configs",
    sa.column("workspace_id"),
    sa.column("workflow"),
    sa.column("event_id"),
    sa.column("ticket_category"),
    sa.column("version"),
    sa.column("amount_minor"),
    sa.column("currency"),
)
submissions = sa.table(
    "submissions",
    sa.column("id", sa.Uuid()),
    sa.column("workspace_id"),
    sa.column("external_registration_id"),
    sa.column("event_id"),
    sa.column("ticket_category"),
    sa.column("idempotency_key"),
    sa.column("fingerprint"),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("review_state"),
    sa.column("review_revision"),
)
extractions = sa.table(
    "extraction_results",
    sa.column("submission_id", sa.Uuid()),
    sa.column("extractor_version"),
    sa.column("workflow"),
    sa.column("config_version"),
    sa.column("expected_minor"),
    sa.column("expected_currency"),
    sa.column("amount_minor"),
    sa.column("currency"),
    sa.column("reference"),
    sa.column("evidence", JSONB()),
    sa.column("readable"),
    sa.column("result"),
)
checks = sa.table(
    "check_results",
    sa.column("submission_id", sa.Uuid()),
    sa.column("position"),
    sa.column("finding", JSONB()),
)

reference_claims = sa.table(
    "payment_reference_claims",
    sa.column("workspace_id"),
    sa.column("provider_namespace"),
    sa.column("reference"),
    sa.column("external_registration_id"),
)


replacement_links = sa.table(
    "replacement_links",
    sa.column("workspace_id"),
    sa.column("original_id", sa.Uuid()),
    sa.column("request_revision"),
    sa.column("replacement_id", sa.Uuid()),
)


@dataclass(frozen=True)
class Postgres:
    engine: Engine
    workspace_id: str

    @contextmanager
    def transaction(self) -> Iterator[PostgresTransaction]:
        with self.engine.begin() as connection:
            yield PostgresTransaction(connection, self.workspace_id)


@dataclass(frozen=True)
class PostgresTransaction:
    connection: Connection
    workspace_id: str

    def claim(self, registration: Registration, key: str, fingerprint: str) -> UUID | None:
        receipt_id = uuid4()
        statement = (
            insert(submissions)
            .values(
                id=receipt_id,
                workspace_id=self.workspace_id,
                idempotency_key=key,
                fingerprint=fingerprint,
                **asdict(registration),
            )
            .on_conflict_do_nothing(index_elements=["workspace_id", "idempotency_key"])
            .returning(submissions.c.id)
        )
        return receipt_id if self.connection.execute(statement).scalar_one_or_none() else None

    def resolve_fee(self, registration: Registration) -> Fee | None:
        statement = (
            sa.select(
                configs.c.workflow, configs.c.version, configs.c.amount_minor, configs.c.currency
            )
            .where(
                configs.c.workspace_id == self.workspace_id,
                configs.c.workflow == WORKFLOW,
                configs.c.event_id == registration.event_id,
                configs.c.ticket_category == registration.ticket_category,
            )
            .order_by(configs.c.version.desc())
            .limit(1)
        )
        row = self.connection.execute(statement).first()
        return Fee(*row) if row is not None else None

    def claim_reference(
        self, provider_namespace: str, reference: str, external_registration_id: str
    ) -> bool:
        key = {
            "workspace_id": self.workspace_id,
            "provider_namespace": provider_namespace,
            "reference": reference,
        }
        claim = (
            insert(reference_claims)
            .values(**key, external_registration_id=external_registration_id)
            .on_conflict_do_nothing(index_elements=list(key))
            .returning(reference_claims.c.reference)
        )
        if self.connection.execute(claim).scalar_one_or_none() is not None:
            return True

        # A new statement at READ COMMITTED sees the owner after any concurrent insert commits.
        owner_matches = (
            sa.select(reference_claims.c.external_registration_id == external_registration_id)
            .select_from(reference_claims)
            .filter_by(**key)
        )
        return bool(self.connection.execute(owner_matches).scalar_one())

    def save(self, result: Result) -> None:
        fee = result.fee
        receipt = result.receipt
        self.connection.execute(
            sa.insert(extractions).values(
                submission_id=result.id,
                extractor_version=result.extractor_version,
                workflow=fee.workflow,
                config_version=fee.version,
                expected_minor=fee.amount_minor,
                expected_currency=fee.currency,
                amount_minor=receipt.amount_minor,
                currency=receipt.currency,
                reference=receipt.reference,
                evidence={field: asdict(item) for field, item in receipt.evidence.items()},
                readable=receipt.readable,
                result=result.outcome,
            )
        )
        if result.findings:
            self.connection.execute(
                sa.insert(checks),
                [
                    {"submission_id": result.id, "position": position, "finding": asdict(finding)}
                    for position, finding in enumerate(result.findings)
                ],
            )

    def by_key(self, key: str) -> SavedAttempt | None:
        # At READ COMMITTED this statement sees the winner after ON CONFLICT waits for commit.
        row = (
            self.connection.execute(self._results().where(submissions.c.idempotency_key == key))
            .mappings()
            .one_or_none()
        )
        return SavedAttempt(row["fingerprint"], self._restore(row)) if row is not None else None

    def by_id(self, submission_id: UUID, *, include_replacements: bool = False) -> Result | None:
        query = self._results().where(submissions.c.id == submission_id)
        if not include_replacements:
            query = query.where(
                ~sa.exists().where(replacement_links.c.replacement_id == submissions.c.id)
            )
        row = self.connection.execute(query).mappings().one_or_none()
        return self._restore(row) if row is not None else None

    def _results(self) -> sa.Select[tuple[object, ...]]:
        return (
            sa.select(submissions, extractions)
            .join(extractions, submissions.c.id == extractions.c.submission_id)
            .where(submissions.c.workspace_id == self.workspace_id)
        )

    def _restore(self, row: RowMapping) -> Result:
        findings = self.connection.execute(
            sa.select(checks.c.finding)
            .where(checks.c.submission_id == row["id"])
            .order_by(checks.c.position)
        ).scalars()
        return Result(
            row["id"],
            Registration(row["external_registration_id"], row["event_id"], row["ticket_category"]),
            Fee(
                row["workflow"],
                row["config_version"],
                row["expected_minor"],
                row["expected_currency"],
            ),
            Receipt(
                row["amount_minor"],
                row["currency"],
                row["reference"],
                {field: Evidence(**item) for field, item in row["evidence"].items()},
                row["readable"],
            ),
            tuple(
                Finding(
                    item["code"],
                    item["field"],
                    item["expected_minor"],
                    item["observed_minor"],
                    Evidence(**item["evidence"]) if item["evidence"] is not None else None,
                )
                for item in findings
            ),
            row["result"],
            row["extractor_version"],
        )
