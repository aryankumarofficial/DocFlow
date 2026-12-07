from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from docflow.application.submissions import (
    MAX_RECEIPT_BYTES,
    Intake,
    ReceiptChecks,
    ReceiptExtraction,
    Registration,
)
from docflow.infrastructure.db.submissions import Postgres
from docflow.infrastructure.extraction.pdf import EXTRACTOR_VERSION, extract_receipt
from docflow.main import DEMO_PROVIDER_NAMESPACE, DEMO_WORKSPACE, create_app
from evaluation import m34_current_payment
from tests.current_payment_fixtures import competing_entries, competing_row
from tests.synthetic import MATCH, pdf_bytes

FIELDS = {
    "external_registration_id": "SYNTH-001",
    "event_id": "training-demo",
    "ticket_category": "standard",
}


@pytest.fixture
def client(database: URL) -> Iterator[TestClient]:
    with TestClient(create_app(database)) as api:
        yield api


def upload(
    client: TestClient,
    key: str,
    data: bytes,
    *,
    media: str = "application/pdf",
    fields: dict[str, str] = FIELDS,
) -> Response:
    return client.post(
        "/v1/submissions",
        headers={"Idempotency-Key": key},
        data=fields,
        files={"receipt": ("synthetic.pdf", data, media)},
    )


@pytest.mark.parametrize(
    ("lines", "amount", "reference", "code", "field"),
    [
        (MATCH, 49900, "000123", None, None),
        (("Amount paid: INR 349.00", MATCH[1]), 34900, "000123", "amount_mismatch", "amount_minor"),
        (("Currency: INR", MATCH[1]), None, "000123", "missing_field", "amount_minor"),
        ((MATCH[0],), 49900, None, "missing_field", "reference"),
    ],
)
def test_creates_and_reads_saved_results(
    client: TestClient,
    lines: tuple[str, ...],
    amount: int | None,
    reference: str | None,
    code: str | None,
    field: str | None,
) -> None:
    response = upload(client, str(uuid4()), pdf_bytes(lines))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["registration"] == FIELDS
    assert body["workflow"] == "training_registration_v1"
    assert (body["config_version"], body["expected_minor"], body["expected_currency"]) == (
        1,
        49900,
        "INR",
    )
    assert body["fields"] == {
        "amount_minor": amount,
        "currency": "INR",
        "reference": reference,
        "paid_on": None,
    }
    assert body["result"] == ("needs_review" if code else "checks_passed")
    if code:
        assert len(body["checks"]) == 1
        assert body["checks"][0]["code"] == code
        assert body["checks"][0]["field"] == field
    else:
        assert body["checks"] == []
    if code == "amount_mismatch":
        assert body["checks"][0] == {
            "code": code,
            "field": field,
            "expected_minor": 49900,
            "observed_minor": 34900,
            "evidence": {"page": 1, "snippet": lines[0]},
        }
    loaded = client.get(response.headers["location"])
    assert loaded.status_code == 200
    assert loaded.json() == body


def test_valid_image_only_returns_saved_unreadable_document(client: TestClient) -> None:
    response = upload(client, str(uuid4()), pdf_bytes(image_only=True))
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["result"] == "needs_review"
    assert [finding["code"] for finding in result["checks"]] == ["unreadable_document"]
    assert result["evidence"] == {}
    assert result["fields"] == dict.fromkeys(("amount_minor", "currency", "reference", "paid_on"))
    assert client.get(f"/v1/submissions/{result['id']}").json() == result


@pytest.mark.parametrize(
    ("pdf", "media", "status", "code"),
    [
        (b"not a PDF", "application/pdf", 422, "invalid_pdf"),
        (b"%PDF-1.4\ninvalid", "application/pdf", 422, "invalid_pdf"),
        (b"not a PDF", "text/plain", 415, "unsupported_media"),
        (b"x" * (MAX_RECEIPT_BYTES + 1), "application/pdf", 413, "receipt_limit"),
        (pdf_bytes(*([MATCH] * 6)), "application/pdf", 413, "receipt_limit"),
    ],
)
def test_rejects_invalid_upload_and_allows_key_to_retry(
    client: TestClient,
    pdf: bytes,
    media: str,
    status: int,
    code: str,
) -> None:
    key = str(uuid4())
    response = upload(client, key, pdf, media=media)
    assert response.status_code == status
    assert response.json()["code"] == code
    assert response.json()["request_id"]
    assert upload(client, key, pdf_bytes(MATCH)).status_code == 201


def test_bounded_chunked_multipart_and_five_page_pdf(client: TestClient) -> None:
    def oversize_body() -> Iterator[bytes]:
        yield (
            b'--limits\r\nContent-Disposition: form-data; name="receipt"; filename="test.pdf"\r\n'
            b"Content-Type: application/pdf\r\n\r\n"
        )
        for _ in range(81):
            yield b"x" * 65_536

    response = client.post(
        "/v1/submissions",
        content=oversize_body(),
        headers={
            "Content-Type": "multipart/form-data; boundary=limits",
            "Idempotency-Key": "limit",
        },
    )
    assert response.status_code == 413
    assert upload(client, "limit", pdf_bytes(*([MATCH] * 5))).status_code == 201


def test_fee_selection_and_snapshot(client: TestClient, database: URL) -> None:
    data = pdf_bytes(MATCH)
    assert (
        upload(client, str(uuid4()), data, fields=FIELDS | {"expected_amount": "1"}).status_code
        == 422
    )
    assert (
        upload(client, str(uuid4()), data, fields=FIELDS | {"workspace_id": "other"}).status_code
        == 422
    )
    student = upload(client, str(uuid4()), data, fields=FIELDS | {"ticket_category": "student"})
    assert student.json()["expected_minor"] == 29900
    fields = FIELDS | {"event_id": "training-advanced"}
    assert (
        upload(client, str(uuid4()), data, fields=fields | {"ticket_category": "student"}).json()[
            "code"
        ]
        == "unknown_fee"
    )
    key = str(uuid4())
    old = upload(client, key, data, fields=fields)
    assert old.status_code == 201
    assert (old.json()["expected_minor"], old.json()["config_version"]) == (79900, 1)
    engine = create_engine(database)
    try:
        with engine.begin() as con:
            con.execute(
                text("""
                INSERT INTO workflow_configs
                (workspace_id, workflow, event_id, ticket_category, version, amount_minor, currency)
                VALUES ('demo', 'training_registration_v1', 'training-advanced', 'standard',
                        2, 89900, 'USD')
            """)
            )
        new = upload(client, str(uuid4()), data, fields=fields)
        assert (
            new.json()["expected_minor"],
            new.json()["expected_currency"],
            new.json()["config_version"],
        ) == (89900, "USD", 2)
        assert client.get(old.headers["location"]).json() == old.json()
        assert upload(client, key, data, fields=fields).json() == old.json()
    finally:
        with engine.begin() as con:
            con.execute(
                text("""
                DELETE FROM workflow_configs
                WHERE workspace_id = 'demo' AND event_id = 'training-advanced' AND version = 2
            """)
            )
        engine.dispose()


def test_replay_and_changed_bytes_or_fields(client: TestClient) -> None:
    key = str(uuid4())
    data = pdf_bytes(MATCH)
    first = upload(client, key, data)
    assert first.status_code == 201
    replay = upload(client, key, data)
    assert replay.status_code == 200
    assert replay.json() == first.json()
    for response in (
        upload(client, key, pdf_bytes(MATCH, ("Different bytes",))),
        upload(client, key, data, fields=FIELDS | {"external_registration_id": "SYNTH-002"}),
        upload(client, key, data, fields=FIELDS | {"ticket_category": "student"}),
        upload(client, key, data, fields=FIELDS | {"event_id": "training-advanced"}),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "idempotency_conflict"
    assert client.get(first.headers["location"]).json() == first.json()


def test_concurrent_replay_commits_one_result(client: TestClient, database: URL) -> None:
    data = pdf_bytes(("Amount paid: INR 349.00", MATCH[1]))
    key = str(uuid4())
    ready = Barrier(6)

    def submit() -> Response:
        ready.wait(timeout=10)
        return upload(client, key, data)

    with ThreadPoolExecutor(max_workers=6) as workers:
        responses = [
            future.result(timeout=20) for future in [workers.submit(submit) for _ in range(6)]
        ]
    assert sorted(r.status_code for r in responses) == [200] * 5 + [201]
    body = responses[0].json()
    assert all(response.json() == body for response in responses)
    engine = create_engine(database)
    try:
        with engine.connect() as con:
            counts = con.execute(
                text("""
                SELECT count(s.id), count(e.submission_id), count(c.submission_id)
                FROM submissions s
                LEFT JOIN extraction_results e ON e.submission_id = s.id
                LEFT JOIN check_results c ON c.submission_id = s.id
                WHERE s.workspace_id = 'demo' AND s.idempotency_key = :key
            """),
                {"key": key},
            ).one()
            assert tuple(counts) == (1, 1, 1)
    finally:
        engine.dispose()


def test_missing_and_other_workspace_result_are_not_visible(
    client: TestClient,
    database: URL,
) -> None:
    assert client.get(f"/v1/submissions/{uuid4()}").status_code == 404
    assert client.get("/v1/submissions/non-uuid").status_code == 404
    key = str(uuid4())
    first = upload(client, key, pdf_bytes(MATCH))
    row_id = first.json()["id"]
    engine = create_engine(database)
    try:
        with engine.begin() as con:
            con.execute(text("INSERT INTO workspaces (id) VALUES ('other-workspace')"))
            con.execute(
                text("""
                UPDATE submissions SET workspace_id = 'other-workspace' WHERE id = :id
            """),
                {"id": row_id},
            )
        assert client.get(f"/v1/submissions/{row_id}").status_code == 404
        second = upload(client, key, pdf_bytes(MATCH))
        assert second.status_code == 201
        assert second.json()["id"] != row_id
    finally:
        engine.dispose()


def test_failure_after_writing_findings_rolls_back_whole_attempt(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from docflow.application.submissions import Result
    from docflow.infrastructure.db.submissions import PostgresTransaction

    original_save = PostgresTransaction.save

    def fail_after_save(store: PostgresTransaction, result: Result) -> None:
        original_save(store, result)
        assert result.findings
        raise RuntimeError("synthetic transaction failure")

    key = str(uuid4())
    pdf = pdf_bytes(("Amount paid: INR 349.00", MATCH[1]))
    with monkeypatch.context() as patch:
        patch.setattr(PostgresTransaction, "save", fail_after_save)
        with pytest.raises(RuntimeError, match="synthetic transaction failure"):
            upload(client, key, pdf)
    assert upload(client, key, pdf).status_code == 201


@pytest.mark.parametrize("version", [EXTRACTOR_VERSION, m34_current_payment.EXTRACTOR_VERSION])
def test_saved_legacy_result_is_read_and_replayed_after_extractor_upgrade(
    client: TestClient, database: URL, version: int
) -> None:
    key = str(uuid4())
    fields = FIELDS | {"external_registration_id": f"LEGACY-{key}"}
    extract: Callable[[bytes], ReceiptExtraction]
    if version == EXTRACTOR_VERSION:
        pdf = competing_row(f"Payment reference: {key}")

        def extract_v1(data: bytes) -> ReceiptExtraction:
            return ReceiptExtraction(extract_receipt(data))

        extract = extract_v1
    else:
        pdf = competing_entries(key)
        extract = m34_current_payment.extract_current_receipt

    engine = create_engine(database)
    try:
        old_intake = Intake(
            Postgres(engine, DEMO_WORKSPACE).transaction,
            ReceiptChecks(
                extract,
                version,
                DEMO_PROVIDER_NAMESPACE,
            ),
        )
        old, created = old_intake.submit(Registration(**fields), key, pdf)
        assert created and old.outcome == "checks_passed"

        saved = client.get(f"/v1/submissions/{old.id}")
        assert saved.status_code == 200
        assert saved.json()["result"] == "checks_passed"
        assert saved.json()["fields"]["reference"] == key
        assert saved.json()["evidence"]["reference"] == {
            "page": 1,
            "snippet": f"Payment reference: {key}",
        }
        replayed = upload(client, key, pdf, fields=fields)
        assert replayed.status_code == 200
        assert replayed.json() == saved.json()

        fresh = upload(client, str(uuid4()), pdf, fields=fields)
        assert fresh.status_code == 201
        assert fresh.json()["result"] == "needs_review"
        assert fresh.json()["checks"][-1]["code"] == "ambiguous_payment_context"
        assert old_intake.read(old.id) == old
    finally:
        engine.dispose()
