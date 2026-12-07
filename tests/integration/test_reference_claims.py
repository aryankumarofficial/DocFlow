from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

from docflow.application.submissions import Intake, ReceiptChecks, Registration, Result
from docflow.infrastructure.db.submissions import Postgres, PostgresTransaction
from docflow.infrastructure.extraction.current_payment import (
    EXTRACTOR_VERSION,
    extract_current_receipt,
)
from docflow.main import DEMO_PROVIDER_NAMESPACE, DEMO_WORKSPACE, create_app
from tests.conftest import migrate, temporary_database
from tests.integration.test_submissions import FIELDS, upload
from tests.synthetic import MATCH, pdf_bytes


@pytest.fixture
def client(database: URL) -> Iterator[TestClient]:
    with TestClient(create_app(database)) as api:
        yield api


def submit(
    client: TestClient,
    registration_id: str,
    key: str,
    reference: str | None,
) -> Response:
    # Keep the reference on page two and use a distinct label casing for the evidence assertion.
    reference_page = (f"payment reference: {reference}",) if reference is not None else ()
    receipt = pdf_bytes((MATCH[0],), reference_page) if reference_page else pdf_bytes((MATCH[0],))
    return upload(
        client, key, receipt, fields=FIELDS | {"external_registration_id": registration_id}
    )


def test_same_registration_and_replay_preserve_the_original_result(client: TestClient) -> None:
    first = submit(client, "SYNTH-OWNER", "ref-attempt-1", "SAME-REF")
    next_attempt = submit(client, "SYNTH-OWNER", "ref-attempt-2", "SAME-REF")
    replay = submit(client, "SYNTH-OWNER", "ref-attempt-1", "SAME-REF")
    assert (first.status_code, next_attempt.status_code, replay.status_code) == (201, 201, 200)
    assert first.json()["id"] != next_attempt.json()["id"]
    assert first.json()["checks"] == next_attempt.json()["checks"] == []
    assert replay.json() == first.json()

    other = submit(client, "SYNTH-OTHER", "ref-attempt-3", "SAME-REF")
    other_replay = submit(client, "SYNTH-OTHER", "ref-attempt-3", "SAME-REF")
    assert (other.status_code, other_replay.status_code) == (201, 200)
    assert other.json()["checks"][0]["code"] == "reused_reference"
    assert other_replay.json() == other.json()
    assert client.get(first.headers["Location"]).json() == first.json()


def test_cross_registration_flag_uses_only_current_evidence_and_exact_value(
    client: TestClient,
) -> None:
    first = submit(client, "SYNTH-PRIVATE-OWNER", "exact-1", "000AbC")
    assert first.status_code == 201
    assert first.json()["result"] == "checks_passed"

    response = submit(client, "SYNTH-SECOND", "exact-2", "000AbC")
    assert response.status_code == 201
    result = response.json()
    assert result["result"] == "needs_review"
    assert result["review_state"] == "pending"
    assert result["checks"] == [
        {
            "code": "reused_reference",
            "field": "reference",
            "expected_minor": None,
            "observed_minor": None,
            "evidence": {"page": 2, "snippet": "payment reference: 000AbC"},
        }
    ]
    assert "SYNTH-PRIVATE-OWNER" not in response.text
    assert first.json()["id"] not in response.text
    assert client.get(response.headers["Location"]).json() == result
    for key, reference in (("case", "000abc"), ("zero", "AbC")):
        variant = submit(client, f"SYNTH-{key}", f"exact-{key}", reference)
        assert variant.status_code == 201
        assert variant.json()["result"] == "checks_passed"

    spoofed = upload(
        client,
        "explicit-provider",
        pdf_bytes(MATCH),
        fields=FIELDS | {"provider_namespace": "third-party"},
    )
    assert spoofed.status_code == 422


def test_workspace_and_provider_namespaces_are_independent(database: URL) -> None:
    engine = create_engine(database, isolation_level="READ COMMITTED")
    other_workspace = "reference-workspace"
    try:
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO workspaces (id) VALUES (:id)"), {"id": other_workspace})
            conn.execute(
                text("""
                INSERT INTO workflow_configs (workspace_id, workflow, event_id, ticket_category,
                                              version, amount_minor, currency)
                SELECT :id, workflow, event_id, ticket_category, version, amount_minor, currency
                FROM workflow_configs WHERE workspace_id = :demo
                """),
                {"id": other_workspace, "demo": DEMO_WORKSPACE},
            )

        def attempt(workspace: str, provider: str, owner: str, key: str) -> Result:
            intake = Intake(
                Postgres(engine, workspace).transaction,
                ReceiptChecks(extract_current_receipt, EXTRACTOR_VERSION, provider),
            )
            result, created = intake.submit(
                Registration(owner, FIELDS["event_id"], FIELDS["ticket_category"]),
                key,
                pdf_bytes((MATCH[0], "Payment reference: ISOLATED-REF")),
            )
            assert created
            return result

        assert attempt(DEMO_WORKSPACE, DEMO_PROVIDER_NAMESPACE, "SYNTH-A", "iso-1").findings == ()
        assert attempt(other_workspace, DEMO_PROVIDER_NAMESPACE, "SYNTH-B", "iso-2").findings == ()
        assert attempt(DEMO_WORKSPACE, "other-provider", "SYNTH-C", "iso-3").findings == ()
        assert [
            f.code
            for f in attempt(DEMO_WORKSPACE, DEMO_PROVIDER_NAMESPACE, "SYNTH-C", "iso-4").findings
        ] == ["reused_reference"]
    finally:
        engine.dispose()


def count_claims(engine: Engine) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("SELECT count(*) FROM payment_reference_claims")).scalar_one())


def test_missing_and_ambiguous_references_make_no_claim(client: TestClient, database: URL) -> None:
    engine = create_engine(database)
    try:
        previous_count = count_claims(engine)
        missing = submit(client, "SYNTH-NO-REF-1", "miss-1", None)
        ambiguous = upload(
            client,
            "miss-2",
            pdf_bytes((MATCH[0], "Payment reference: UNKNOWN1", "Payment reference: UNKNOWN2")),
            fields=FIELDS | {"external_registration_id": "SYNTH-NO-REF-2"},
        )
        for response in (missing, ambiguous):
            assert response.status_code == 201
            assert response.json()["fields"]["reference"] is None
        assert [check["code"] for check in missing.json()["checks"]] == ["missing_field"]
        assert [check["code"] for check in ambiguous.json()["checks"]] == [
            "missing_field",
            "missing_field",
            "missing_field",
            "ambiguous_payment_context",
        ]
        assert count_claims(engine) == previous_count
    finally:
        engine.dispose()


def test_two_registrations_racing_for_reference_commit_one_owner(
    client: TestClient, database: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready = Barrier(2)
    original_claim = PostgresTransaction.claim_reference

    def claim_at_barrier(
        store: PostgresTransaction, provider: str, reference: str, registration: str
    ) -> bool:
        ready.wait(timeout=10)
        return original_claim(store, provider, reference, registration)

    monkeypatch.setattr(PostgresTransaction, "claim_reference", claim_at_barrier)
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [
            pool.submit(submit, client, f"SYNTH-RACE-{i}", f"race-{i}", "RACE-REF") for i in (1, 2)
        ]
        responses = [request.result(timeout=20) for request in requests]
    assert [response.status_code for response in responses] == [201, 201]
    winner, loser = sorted((response.json() for response in responses), key=lambda x: x["result"])
    assert winner["result"] == "checks_passed" and winner["checks"] == []
    assert loser["result"] == "needs_review"
    assert [check["code"] for check in loser["checks"]] == ["reused_reference"]

    engine = create_engine(database)
    try:
        with engine.connect() as conn:
            owners = (
                conn.execute(
                    text("""
                SELECT external_registration_id FROM payment_reference_claims
                WHERE workspace_id = :workspace AND provider_namespace = :provider
                      AND reference = 'RACE-REF'
                """),
                    {"workspace": DEMO_WORKSPACE, "provider": DEMO_PROVIDER_NAMESPACE},
                )
                .scalars()
                .all()
            )
        assert owners == [winner["registration"]["external_registration_id"]]
        assert client.get(f"/v1/submissions/{loser['id']}").json() == loser
    finally:
        engine.dispose()


def test_failed_intake_rolls_back_reference_owner(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_save = PostgresTransaction.save

    def fail_after_save(store: PostgresTransaction, result: Result) -> None:
        original_save(store, result)
        raise RuntimeError("synthetic intake failure")

    with monkeypatch.context() as patch:
        patch.setattr(PostgresTransaction, "save", fail_after_save)
        with pytest.raises(RuntimeError, match="synthetic intake failure"):
            submit(client, "SYNTH-FAILED", "rolled-back-1", "ROLLBACK-REF")
    retry = submit(client, "SYNTH-RECOVERY", "rolled-back-2", "ROLLBACK-REF")
    assert retry.status_code == 201
    assert retry.json()["checks"] == []


def test_migration_backfills_earliest_legacy_owner_and_preserves_saved_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with temporary_database() as legacy_db, TestClient(create_app(legacy_db)) as api:
        migrate(legacy_db, revision="0003_reviewer_decisions")
        with monkeypatch.context() as old_intake:
            # Run intake and save using the M2.1 schema and behavior.
            old_intake.setattr(PostgresTransaction, "claim_reference", lambda *_: True)
            records = [submit(api, f"SYNTH-OLD-{i}", f"old-{i}", "LEGACY-REF") for i in range(3)]
            missing = submit(api, "SYNTH-OLD-MISSING", "old-missing", None)
        assert all(row.status_code == 201 and row.json()["checks"] == [] for row in records)
        assert missing.status_code == 201
        tied = sorted(records, key=lambda row: row.json()["id"])[1:]
        owner = tied[0].json()["registration"]["external_registration_id"]
        nonowner = tied[1].json()["registration"]["external_registration_id"]

        engine = create_engine(legacy_db)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("""
                    UPDATE submissions SET created_at = statement_timestamp() - interval '1 day'
                    WHERE id IN (:first, :second)
                    """),
                    {"first": tied[0].json()["id"], "second": tied[1].json()["id"]},
                )
            migrate(legacy_db)
            with engine.connect() as conn:
                claims = conn.execute(
                    text("""
                    SELECT provider_namespace, reference, external_registration_id
                    FROM payment_reference_claims
                    """)
                ).all()
            assert [tuple(claim) for claim in claims] == [
                (DEMO_PROVIDER_NAMESPACE, "LEGACY-REF", owner)
            ]
            for row in [*records, missing]:
                assert api.get(row.headers["Location"]).json() == row.json()

            owner_attempt = submit(api, owner, "legacy-owner", "LEGACY-REF")
            next_attempt = submit(api, nonowner, "legacy-nonowner", "LEGACY-REF")
            assert (owner_attempt.status_code, next_attempt.status_code) == (201, 201)
            assert owner_attempt.json()["checks"] == []
            assert [check["code"] for check in next_attempt.json()["checks"]] == [
                "reused_reference"
            ]
            other_record = tied[1].json()
            replay = submit(api, nonowner, "old-" + nonowner.rsplit("-", 1)[1], "LEGACY-REF")
            assert replay.status_code == 200
            assert replay.json() == other_record
        finally:
            engine.dispose()
