from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Auth, Response
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from docflow.application.reviews import ReviewPosition
from docflow.infrastructure.db.reviews import PostgresReviewTransaction
from docflow.main import create_app
from tests.conftest import migrate, temporary_database
from tests.current_payment_fixtures import (
    competing_entries,
    competing_row,
    current_with_history,
    explicit_current_panel,
    short_with_superseded_copy,
)
from tests.integration.test_submissions import FIELDS, upload
from tests.synthetic import MATCH, pdf_bytes

AUTH = ("demo-reviewer", "synthetic-test-review-secret")
INBOX = "/v1/submissions"
APPROVE: dict[str, str | int] = {"decision": "approve", "expected_revision": 0}


@pytest.fixture
def reviewer(database: URL, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", AUTH[1])
    with TestClient(
        create_app(database), base_url="http://127.0.0.1", client=("127.0.0.1", 50001)
    ) as client:
        client.auth = AUTH
        yield client


@pytest.fixture
def sql(database: URL) -> Iterator[Connection]:
    engine = create_engine(database)
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


def submit(client: TestClient, *, mismatch: bool = False) -> Response:
    fixture_id = uuid4().hex
    amount = "Amount paid: INR 349.00" if mismatch else MATCH[0]
    response = upload(
        client,
        str(uuid4()),
        pdf_bytes((amount, f"Payment reference: {fixture_id}")),
        fields=FIELDS | {"external_registration_id": f"SYNTH-{fixture_id}"},
    )
    assert response.status_code == 201, response.text
    return response


def test_review_access_requires_local_demo_credentials_and_workspace(
    reviewer: TestClient,
    database: URL,
    sql: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved = submit(reviewer)
    submission_id = saved.json()["id"]
    endpoint = f"{INBOX}/{submission_id}/review"
    html_detail = f"/review/{submission_id}"
    with sql.begin():
        sql.execute(text("INSERT INTO workspaces (id) VALUES ('review-other')"))
        sql.execute(
            text("UPDATE submissions SET workspace_id = 'review-other' WHERE id = :id"),
            {"id": submission_id},
        )

    assert reviewer.get(endpoint).status_code == 404
    assert reviewer.get(html_detail).status_code == 404
    assert reviewer.post(endpoint, json=APPROVE).status_code == 404
    assert (
        reviewer.post(endpoint, json=APPROVE | {"workspace_id": "review-other"}).status_code == 422
    )
    assert all(
        row["id"] != submission_id
        for row in reviewer.get(INBOX, params={"workspace_id": "review-other"}).json()["items"]
    )
    with sql.begin():
        assert (
            sql.execute(
                text("SELECT count(*) FROM review_history WHERE submission_id = :id"),
                {"id": submission_id},
            ).scalar_one()
            == 0
        )

    for method, path in [
        ("GET", INBOX),
        ("GET", endpoint),
        ("POST", endpoint),
        ("GET", "/review"),
        ("GET", html_detail),
    ]:
        response = reviewer.request(method, path, auth=Auth(), json=APPROVE)
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Basic")
        assert reviewer.request(method, path, auth=("wrong-actor", AUTH[1])).status_code == 401
        assert reviewer.request(method, path, headers={"Host": "example.test"}).status_code == 403
        assert (
            reviewer.request(method, path, headers={"X-Forwarded-For": "127.0.0.1"}).status_code
            == 403
        )

    with TestClient(
        create_app(database), base_url="http://127.0.0.1", client=("192.0.2.1", 50001)
    ) as remote:
        assert remote.get(INBOX, auth=AUTH).status_code == 403

    monkeypatch.delenv("DOCFLOW_LOCAL_REVIEW_PASSWORD")
    with TestClient(
        create_app(database), base_url="http://127.0.0.1", client=("127.0.0.1", 50001)
    ) as disabled:
        assert disabled.get(INBOX, auth=AUTH).status_code == 403
        assert disabled.post(endpoint, auth=AUTH, json=APPROVE).status_code == 403


def test_inbox_filters_and_cursor_stay_stable_with_ties_and_new_uploads(
    reviewer: TestClient, sql: Connection
) -> None:
    ids = [UUID(submit(reviewer, mismatch=True).json()["id"]) for _ in range(22)]
    with sql.begin():
        sql.execute(
            text("UPDATE submissions SET created_at = statement_timestamp() WHERE id = ANY(:ids)"),
            {"ids": ids},
        )
    query = {"result": "needs_review", "review_state": "pending"}
    first = reviewer.get(INBOX, params=query).json()
    sorted_ids = [str(identifier) for identifier in sorted(ids, reverse=True)]
    assert [row["id"] for row in first["items"]] == sorted_ids[:20]
    assert all(row["findings_count"] == 1 for row in first["items"])

    newer_id = submit(reviewer, mismatch=True).json()["id"]
    later = reviewer.get(INBOX, params=query | {"cursor": first["next_cursor"]}).json()
    assert [row["id"] for row in later["items"]][:2] == sorted_ids[20:]
    assert not set(row["id"] for row in later["items"]) & {*sorted_ids[:20], newer_id}
    assert reviewer.get(INBOX, params=query).json()["items"][0]["id"] == newer_id

    endpoint = f"{INBOX}/{newer_id}/review"
    assert reviewer.post(endpoint, json=APPROVE).status_code == 200
    assert reviewer.get(INBOX, params=query).json()["items"][0]["id"] == sorted_ids[0]
    approved = reviewer.get(INBOX, params=query | {"review_state": "approved"}).json()
    assert approved["items"][0]["id"] == newer_id
    passed = reviewer.get(INBOX, params={"result": "checks_passed", "review_state": "approved"})
    assert all(
        row["id"] != newer_id and row["result"] == "checks_passed" for row in passed.json()["items"]
    )
    for field in ("result", "review_state", "cursor"):
        assert reviewer.get(INBOX, params={field: "invalid"}).status_code == 422


def test_notes_and_attribution_and_append_only_history(
    reviewer: TestClient, sql: Connection
) -> None:
    saved = submit(reviewer, mismatch=True)
    submission_id = saved.json()["id"]
    endpoint = f"{INBOX}/{submission_id}/review"
    assert reviewer.get(endpoint).json() == {
        "submission": saved.json(),
        "review_state": "pending",
        "revision": 0,
        "history": [],
        "replaces": None,
        "replacements": [],
    }

    for decision in ("reject", "request_replacement"):
        for fields in ({}, {"note": " \t\n "}, {"note": None}):
            response = reviewer.post(endpoint, json=APPROVE | {"decision": decision} | fields)
            assert response.status_code == 422
            assert response.json()["field"] == "note"
    for invalid_fields in (
        {"actor": "spoofed"},
        {"reviewer_id": "spoofed"},
        {"expected_revision": "0"},
        {"expected_revision": True},
    ):
        assert reviewer.post(endpoint, json=APPROVE | invalid_fields).status_code == 422
    assert reviewer.post(endpoint, data=APPROVE).status_code == 415

    expected = [
        ("reject", " Illegible total. ", "pending", "rejected", "Illegible total."),
        (
            "request_replacement",
            "Send a clearer copy.",
            "rejected",
            "replacement_requested",
            "Send a clearer copy.",
        ),
        ("approve", None, "replacement_requested", "approved", None),
    ]
    entries = []
    for revision, (decision, note, prior, state, stored_note) in enumerate(expected, 1):
        response = reviewer.post(
            endpoint, json={"decision": decision, "note": note, "expected_revision": revision - 1}
        )
        assert response.status_code == 200, response.text
        event = response.json()
        assert datetime.fromisoformat(event["decided_at"]).utcoffset() is not None
        assert event == {
            "revision": revision,
            "actor": AUTH[0],
            "prior_state": prior,
            "state": state,
            "decision": decision,
            "note": stored_note,
            "decided_at": event["decided_at"],
        }
        entries.append(event)

    assert reviewer.post(endpoint, json=APPROVE).status_code == 409
    detail = reviewer.get(endpoint).json()
    assert detail == {
        "submission": saved.json(),
        "review_state": "approved",
        "revision": 3,
        "history": list(reversed(entries)),
        "replaces": None,
        "replacements": [],
    }
    assert reviewer.get(saved.headers["location"]).json() == saved.json()
    for statement in (
        "UPDATE review_history SET note = 'changed' WHERE submission_id = :id",
        "DELETE FROM review_history WHERE submission_id = :id",
        "TRUNCATE review_history, replacement_links",
    ):
        with pytest.raises(IntegrityError, match="append-only"), sql.begin():
            sql.execute(text(statement), {"id": submission_id})


def test_competing_decisions_commit_one_history_entry(
    reviewer: TestClient, sql: Connection
) -> None:
    submission_id = submit(reviewer).json()["id"]
    endpoint = f"{INBOX}/{submission_id}/review"
    ready = Barrier(2)

    def decide(payload: dict[str, str | int]) -> Response:
        ready.wait(timeout=10)
        return reviewer.post(endpoint, json=payload)

    with ThreadPoolExecutor(max_workers=2) as workers:
        approve = workers.submit(decide, APPROVE)
        reject = workers.submit(decide, APPROVE | {"decision": "reject", "note": "Wrong amount."})
        responses = [approve.result(timeout=20), reject.result(timeout=20)]
    winner, loser = sorted(responses, key=lambda response: response.status_code)
    assert (winner.status_code, loser.status_code) == (200, 409)
    assert loser.json()["code"] == "stale_review"
    detail = reviewer.get(endpoint).json()
    assert detail["review_state"] == winner.json()["state"]
    assert detail["revision"] == 1
    assert detail["history"] == [winner.json()]
    with sql.begin():
        assert (
            sql.execute(
                text("SELECT count(*) FROM review_history WHERE submission_id = :id"),
                {"id": submission_id},
            ).scalar_one()
            == 1
        )


def test_history_insert_failure_rolls_back_decision(reviewer: TestClient, sql: Connection) -> None:
    endpoint = f"{INBOX}/{submit(reviewer).json()['id']}/review"
    with sql.begin():
        sql.execute(
            text("""
            ALTER TABLE review_history ADD CONSTRAINT synthetic_test_failure
            CHECK (note IS DISTINCT FROM 'force audit failure') NOT VALID
        """)
        )
    try:
        with pytest.raises(IntegrityError, match="synthetic_test_failure"):
            reviewer.post(endpoint, json=APPROVE | {"note": "force audit failure"})
        detail = reviewer.get(endpoint).json()
        assert (detail["review_state"], detail["revision"], detail["history"]) == ("pending", 0, [])
        assert reviewer.post(endpoint, json=APPROVE).status_code == 200
    finally:
        with sql.begin():
            sql.execute(text("ALTER TABLE review_history DROP CONSTRAINT synthetic_test_failure"))


def request_replacement(client: TestClient, original_id: str, revision: int = 0) -> None:
    response = client.post(
        f"{INBOX}/{original_id}/review",
        json={
            "decision": "request_replacement",
            "note": "Please send a corrected receipt.",
            "expected_revision": revision,
        },
    )
    assert response.status_code == 200, response.text


def replace(
    client: TestClient,
    original_id: str,
    key: str,
    pdf: bytes,
    revision: int = 1,
    *,
    filename: str = "replacement.pdf",
) -> Response:
    return client.post(
        f"{INBOX}/{original_id}/replacements",
        headers={"Idempotency-Key": key},
        data={"expected_revision": str(revision)},
        files={"receipt": (filename, pdf, "application/pdf")},
    )


def test_replacement_requires_local_reviewer_and_scoped_original(
    reviewer: TestClient, database: URL, sql: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_id = submit(reviewer).json()["id"]
    request_replacement(reviewer, original_id)
    endpoint = f"{INBOX}/{original_id}/replacements"
    key = str(uuid4())
    pdf = pdf_bytes(MATCH)
    for auth in (Auth(), ("wrong-actor", AUTH[1])):
        response = reviewer.post(endpoint, auth=auth)
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Basic")
    for headers in ({"Host": "example.test"}, {"X-Forwarded-For": "127.0.0.1"}):
        assert reviewer.post(endpoint, headers=headers).status_code == 403
    with TestClient(
        create_app(database), base_url="http://127.0.0.1", client=("192.0.2.1", 50001)
    ) as remote:
        assert remote.post(endpoint, auth=AUTH).status_code == 403
    monkeypatch.delenv("DOCFLOW_LOCAL_REVIEW_PASSWORD")
    with TestClient(
        create_app(database), base_url="http://127.0.0.1", client=("127.0.0.1", 50001)
    ) as disabled:
        assert disabled.post(endpoint, auth=AUTH).status_code == 403

    injected = reviewer.post(
        endpoint,
        headers={"Idempotency-Key": key},
        data={"expected_revision": "1", "workspace_id": "replacement-other"},
        files={"receipt": ("receipt.pdf", pdf, "application/pdf")},
    )
    assert injected.status_code == 422
    with sql.begin():
        sql.execute(text("INSERT INTO workspaces (id) VALUES ('replacement-other')"))
        sql.execute(
            text("UPDATE submissions SET workspace_id = 'replacement-other' WHERE id = :id"),
            {"id": original_id},
        )
    assert replace(reviewer, original_id, key, pdf).status_code == 404
    assert replace(reviewer, str(uuid4()), key, pdf).status_code == 404
    with sql.begin():
        assert (
            sql.execute(
                text("SELECT count(*) FROM submissions WHERE idempotency_key = :key"), {"key": key}
            ).scalar_one()
            == 0
        )


def test_replacement_rejects_stale_ineligible_and_fulfilled_requests(
    reviewer: TestClient,
) -> None:
    original_id = submit(reviewer).json()["id"]
    endpoint = f"{INBOX}/{original_id}/review"
    key = str(uuid4())
    pdf = pdf_bytes(MATCH)
    pending = replace(reviewer, original_id, key, pdf, 0)
    assert (pending.status_code, pending.json()["code"]) == (409, "replacement_not_requested")

    request_replacement(reviewer, original_id)
    stale = replace(reviewer, original_id, key, pdf, 0)
    assert (stale.status_code, stale.json()["code"]) == (409, "stale_review")
    assert reviewer.post(endpoint, json=APPROVE | {"expected_revision": 1}).status_code == 200
    revoked = replace(reviewer, original_id, key, pdf, 2)
    assert (revoked.status_code, revoked.json()["code"]) == (409, "replacement_not_requested")

    request_replacement(reviewer, original_id, revision=2)
    invalid = replace(reviewer, original_id, key, b"not a pdf", 3)
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_pdf")
    uploaded = replace(reviewer, original_id, key, pdf, 3)
    assert uploaded.status_code == 201
    fulfilled = replace(reviewer, original_id, str(uuid4()), pdf, 3)
    assert (fulfilled.status_code, fulfilled.json()["code"]) == (
        409,
        "replacement_already_uploaded",
    )

    request_replacement(reviewer, original_id, revision=3)
    other = submit(reviewer).json()
    reference_line = f"Payment reference: {other['fields']['reference']}"
    next_upload = replace(
        reviewer, original_id, str(uuid4()), pdf_bytes((MATCH[0],), (reference_line,)), 4
    )
    assert next_upload.status_code == 201
    flagged = next_upload.json()
    assert flagged["result"] == "needs_review"
    assert [check["code"] for check in flagged["checks"]] == ["reused_reference"]
    assert flagged["checks"][0]["evidence"] == {"page": 2, "snippet": reference_line}
    links = reviewer.get(endpoint).json()["replacements"]
    assert [(link["request_revision"], link["replacement_id"]) for link in links] == [
        (4, next_upload.json()["id"]),
        (3, uploaded.json()["id"]),
    ]


def test_replacement_uses_original_fee_and_preserves_evidence_and_decision_history(
    reviewer: TestClient, sql: Connection
) -> None:
    original = submit(reviewer, mismatch=True).json()
    original_id = original["id"]
    endpoint = f"{INBOX}/{original_id}/review"
    request_replacement(reviewer, original_id)
    before = reviewer.get(endpoint).json()

    with sql.begin():
        sql.execute(
            text("""
            INSERT INTO workflow_configs
                (workspace_id, workflow, event_id, ticket_category, version, amount_minor, currency)
            VALUES
                ('demo', 'training_registration_v1', 'training-demo', 'standard', 99, 79900, 'USD')
        """)
        )
    try:
        reference_line = f"Payment reference: {original['fields']['reference']}"
        pdf = pdf_bytes((MATCH[0],), (reference_line,))
        uploaded = replace(reviewer, original_id, str(uuid4()), pdf)
        assert uploaded.status_code == 201, uploaded.text
        attempt = uploaded.json()
        assert attempt["registration"] == original["registration"]
        for field in ("workflow", "config_version", "expected_currency", "expected_minor"):
            assert attempt[field] == original[field]
        assert attempt["result"] == "checks_passed"
        assert attempt["checks"] == []
        assert attempt["evidence"]["reference"] == {"page": 2, "snippet": reference_line}

        link = {"original_id": original_id, "request_revision": 1, "replacement_id": attempt["id"]}
        assert reviewer.get(f"{INBOX}/{attempt['id']}", auth=Auth()).status_code == 404
        assert reviewer.get(f"/submissions/{attempt['id']}", auth=Auth()).status_code == 404
        assert reviewer.get(uploaded.headers["location"], auth=Auth()).status_code == 401
        child = reviewer.get(uploaded.headers["location"]).json()
        assert child == {
            "submission": attempt,
            "review_state": "pending",
            "revision": 0,
            "history": [],
            "replaces": link,
            "replacements": [],
        }
        assert reviewer.post(uploaded.headers["location"], json=APPROVE).status_code == 200
        assert reviewer.get(endpoint).json() == before | {"replacements": [link]}
        assert reviewer.get(f"{INBOX}/{original_id}").json() == original
    finally:
        with sql.begin():
            sql.execute(text("DELETE FROM workflow_configs WHERE version = 99"))


def test_replacement_replays_after_later_decisions_and_conflicts_on_changed_input(
    reviewer: TestClient,
) -> None:
    original_id = submit(reviewer).json()["id"]
    other_id = submit(reviewer).json()["id"]
    request_replacement(reviewer, original_id)
    request_replacement(reviewer, other_id)
    key = str(uuid4())
    pdf = pdf_bytes(MATCH)
    first = replace(reviewer, original_id, key, pdf)
    assert first.status_code == 201
    assert reviewer.post(first.headers["location"], json=APPROVE).status_code == 200
    assert (
        reviewer.post(
            f"{INBOX}/{original_id}/review", json=APPROVE | {"expected_revision": 1}
        ).status_code
        == 200
    )

    replay = replace(reviewer, original_id, key, pdf, filename="renamed.pdf")
    assert replay.status_code == 200
    assert replay.headers["location"] == first.headers["location"]
    assert replay.json() == first.json()
    for changed in (
        replace(reviewer, original_id, key, pdf_bytes((MATCH[0],))),
        replace(reviewer, original_id, key, pdf, 2),
        replace(reviewer, other_id, key, pdf),
        upload(reviewer, key, pdf),
    ):
        assert (changed.status_code, changed.json()["code"]) == (409, "idempotency_conflict")

    intake_key = str(uuid4())
    assert upload(reviewer, intake_key, pdf).status_code == 201
    conflict = replace(reviewer, other_id, intake_key, pdf)
    assert (conflict.status_code, conflict.json()["code"]) == (409, "idempotency_conflict")


@pytest.mark.parametrize("same_key", [False, True])
def test_concurrent_replacement_uploads_commit_one_attempt(
    reviewer: TestClient, sql: Connection, same_key: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = submit(reviewer, mismatch=True).json()
    original_id = original["id"]
    request_replacement(reviewer, original_id)
    pdf = pdf_bytes((MATCH[0], f"Payment reference: {original['fields']['reference']}"))
    key = str(uuid4())
    other_key = key if same_key else str(uuid4())
    ready = Barrier(2)

    original_position = PostgresReviewTransaction.position

    def position_at_barrier(
        store: PostgresReviewTransaction, submission_id: UUID, *, lock: bool = False
    ) -> ReviewPosition | None:
        if lock:
            ready.wait(timeout=10)
        return original_position(store, submission_id, lock=lock)

    monkeypatch.setattr(PostgresReviewTransaction, "position", position_at_barrier)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(replace, reviewer, original_id, key, pdf)
        second = workers.submit(replace, reviewer, original_id, other_key, pdf)
        responses = [first.result(timeout=20), second.result(timeout=20)]
    created = next(response for response in responses if response.status_code == 201)
    other = next(response for response in responses if response is not created)
    if same_key:
        assert other.status_code == 200
        assert other.json() == created.json()
    else:
        assert (other.status_code, other.json()["code"]) == (409, "replacement_already_uploaded")
    with sql.begin():
        assert (
            sql.execute(
                text("SELECT count(*) FROM submissions WHERE idempotency_key = ANY(:keys)"),
                {"keys": [key, other_key]},
            ).scalar_one()
            == 1
        )
        assert sql.execute(
            text("SELECT replacement_id FROM replacement_links WHERE original_id = :id"),
            {"id": original_id},
        ).scalar_one() == UUID(created.json()["id"])


def test_replacement_link_failure_rolls_back_attempt_and_reference_claim(
    reviewer: TestClient, sql: Connection
) -> None:
    original_id = submit(reviewer).json()["id"]
    request_replacement(reviewer, original_id)
    key = str(uuid4())
    reference = uuid4().hex
    pdf = pdf_bytes((MATCH[0], f"Payment reference: {reference}"))
    with sql.begin():
        sql.execute(
            text("""
            ALTER TABLE replacement_links ADD CONSTRAINT synthetic_link_failure
            CHECK (false) NOT VALID
        """)
        )
    try:
        with pytest.raises(IntegrityError, match="synthetic_link_failure"):
            replace(reviewer, original_id, key, pdf)
        with sql.begin():
            assert (
                sql.execute(
                    text("SELECT count(*) FROM submissions WHERE idempotency_key = :key"),
                    {"key": key},
                ).scalar_one()
                == 0
            )
            assert (
                sql.execute(
                    text(
                        "SELECT count(*) FROM payment_reference_claims WHERE reference = :reference"
                    ),
                    {"reference": reference},
                ).scalar_one()
                == 0
            )
        assert reviewer.get(f"{INBOX}/{original_id}/review").json()["replacements"] == []
    finally:
        with sql.begin():
            sql.execute(
                text("ALTER TABLE replacement_links DROP CONSTRAINT synthetic_link_failure")
            )
    assert replace(reviewer, original_id, key, pdf).status_code == 201


def test_migration_keeps_existing_replacement_request_uploadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", AUTH[1])
    with temporary_database() as legacy_db:
        migrate(legacy_db, revision="0004_payment_reference_claims")
        with TestClient(
            create_app(legacy_db), base_url="http://127.0.0.1", client=("127.0.0.1", 50001)
        ) as api:
            api.auth = AUTH
            original = submit(api, mismatch=True).json()
            original_id = original["id"]
            review_url = f"{INBOX}/{original_id}/review"
            event = api.post(
                review_url,
                json={
                    "decision": "request_replacement",
                    "note": "This request predates replacement uploads.",
                    "expected_revision": 0,
                },
            )
            assert event.status_code == 200
            migrate(legacy_db)
            detail = api.get(review_url).json()
            assert detail["submission"] == original
            assert detail["history"] == [event.json()]
            assert detail["replacements"] == []
            response = replace(api, original_id, str(uuid4()), pdf_bytes(MATCH))
            assert response.status_code == 201
            assert api.get(review_url).json()["history"] == [event.json()]


@pytest.mark.parametrize("as_replacement", [False, True], ids=["initial", "replacement"])
@pytest.mark.parametrize(
    ("layout", "amount", "amount_evidence", "checks"),
    [
        ("competing-row", None, None, ["missing_field"] * 3 + ["ambiguous_payment_context"]),
        (
            "incomplete-competitor",
            None,
            None,
            ["missing_field"] * 3 + ["ambiguous_payment_context"],
        ),
        ("clean-current", 49900, (2, MATCH[0]), []),
        ("short-current", 34900, (2, "Amount received [INR 349.00]"), ["amount_mismatch"]),
        ("current-panel", 49900, (1, "Received funds [INR 499.00]"), []),
    ],
)
def test_current_payment_context_is_saved_and_replayed(
    reviewer: TestClient,
    as_replacement: bool,
    layout: str,
    amount: int | None,
    amount_evidence: tuple[int, str] | None,
    checks: list[str],
) -> None:
    token = f"DEV-{uuid4().hex}"
    reference = f"Payment reference: {token}"
    if layout == "competing-row":
        pdf = competing_row(reference)
    elif layout == "clean-current":
        pdf = current_with_history(reference)
    elif layout == "incomplete-competitor":
        pdf = competing_entries(token, incomplete=True)
    elif layout == "short-current":
        pdf = short_with_superseded_copy(token, amount="349.00")
    else:
        assert layout == "current-panel"
        pdf = explicit_current_panel(token)
    key = str(uuid4())
    if as_replacement:
        original = submit(reviewer, mismatch=True).json()
        request_replacement(reviewer, original["id"])
        first = replace(reviewer, original["id"], key, pdf)
        replayed = replace(reviewer, original["id"], key, pdf)
        assert reviewer.get(f"{INBOX}/{original['id']}").json() == original
    else:
        fields = FIELDS | {"external_registration_id": token}
        first = upload(reviewer, key, pdf, fields=fields)
        replayed = upload(reviewer, key, pdf, fields=fields)

    assert first.status_code == 201, first.text
    body = first.json()
    assert replayed.status_code == 200
    assert replayed.json() == body
    saved = reviewer.get(first.headers["location"]).json()
    assert (saved["submission"] if as_replacement else saved) == body
    assert body["result"] == ("needs_review" if checks else "checks_passed")
    assert [item["code"] for item in body["checks"]] == checks
    assert body["fields"]["amount_minor"] == amount
    if amount_evidence is None:
        assert body["fields"] == dict.fromkeys(("amount_minor", "currency", "reference", "paid_on"))
        assert body["evidence"] == {}
    else:
        assert body["fields"]["reference"] == token
        page, snippet = amount_evidence
        if layout == "short-current":
            snippet += f"  Transfer trace [{token}]"
            assert body["checks"][0]["expected_minor"] == 49900
            assert body["checks"][0]["observed_minor"] == 34900
        assert body["evidence"]["amount_minor"] == {"page": page, "snippet": snippet}

    other = upload(
        reviewer,
        str(uuid4()),
        pdf_bytes((MATCH[0], f"Payment reference: {token}")),
        fields=FIELDS | {"external_registration_id": f"OTHER-{token}"},
    )
    assert other.status_code == 201, other.text
    assert [item["code"] for item in other.json()["checks"]] == (
        [] if amount is None else ["reused_reference"]
    )
    if layout in {"short-current", "current-panel"}:
        archived = upload(
            reviewer,
            str(uuid4()),
            pdf_bytes((MATCH[0], f"Payment reference: OLD-{token}")),
            fields=FIELDS | {"external_registration_id": f"ARCHIVE-{token}"},
        )
        assert archived.status_code == 201, archived.text
        assert archived.json()["checks"] == []
