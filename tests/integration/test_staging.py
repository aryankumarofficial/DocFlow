from pathlib import Path
from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from docflow.main import create_app as create_local_app
from docflow.staging import create_app
from tests.conftest import migrate, temporary_database
from tests.integration.test_submissions import FIELDS, upload

RECEIPTS = Path(__file__).resolve().parents[2] / "evaluation" / "v1_release"


@pytest.fixture
def reviewer_auth() -> tuple[str, str]:
    return "demo-reviewer", token_urlsafe(24)


def test_staging_configuration(
    monkeypatch: pytest.MonkeyPatch, reviewer_auth: tuple[str, str]
) -> None:
    monkeypatch.delenv("DOCFLOW_MODE", raising=False)
    monkeypatch.delenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="synthetic-read-only"):
        create_app()

    monkeypatch.setenv("DOCFLOW_MODE", "synthetic-read-only")
    with pytest.raises(RuntimeError, match="docflow.staging:create_app"):
        create_local_app()
    with pytest.raises(RuntimeError, match="Set DATABASE_URL"):
        create_app()
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://")
    with pytest.raises(RuntimeError, match="valid DATABASE_URL"):
        create_app()
    monkeypatch.setenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", reviewer_auth[1])
    with pytest.raises(RuntimeError, match="Remove DOCFLOW_LOCAL_REVIEW_PASSWORD"):
        create_app()


def test_staging_routes_and_readiness(
    monkeypatch: pytest.MonkeyPatch, reviewer_auth: tuple[str, str]
) -> None:
    monkeypatch.setenv("DOCFLOW_MODE", "synthetic-read-only")
    monkeypatch.delenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", raising=False)
    with temporary_database() as database:
        monkeypatch.setenv("DATABASE_URL", database.render_as_string(hide_password=False))
        with TestClient(
            create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 50001)
        ) as app:
            assert app.get("/healthz").json() == {"status": "ok"}
            response = app.get("/readyz")
            assert (response.status_code, response.json()) == (503, {"status": "unavailable"})

            migrate(database, revision="0004_payment_reference_claims")
            assert app.get("/readyz").status_code == 503
            migrate(database)
            assert app.get("/readyz").status_code == 200
            assert app.get("/readyz").json() == {"status": "ready"}

            demo = app.get("/")
            assert demo.status_code == 200
            for label in (
                "Checks passed",
                "Fee mismatch",
                "Ambiguous payment",
                "Reference reuse",
                "Retry",
                "Reviewer replacement history",
            ):
                assert label in demo.text
            assert "Payment verified" not in demo.text
            assert "<form" not in demo.text
            for path in (
                "/docs",
                "/openapi.json",
                "/review",
                "/review/synthetic",
                "/submissions/synthetic",
                "/v1/submissions",
                "/v1/submissions/synthetic",
                "/v1/submissions/synthetic/review",
                "/v1/submissions/synthetic/replacements",
            ):
                assert app.get(path, auth=reviewer_auth).status_code == 404
                assert app.post(path, auth=reviewer_auth).status_code == 404
            assert app.post("/").status_code == 405

            engine = create_engine(database)
            try:
                with engine.begin() as connection:
                    connection.execute(text("UPDATE workflow_configs SET amount_minor = 1"))
                assert app.get("/readyz").status_code == 503
                assert app.get("/healthz").status_code == 200
                assert app.get("/").text == demo.text
            finally:
                engine.dispose()


def test_private_walkthrough(
    database: URL, monkeypatch: pytest.MonkeyPatch, reviewer_auth: tuple[str, str]
) -> None:
    monkeypatch.delenv("DOCFLOW_MODE", raising=False)
    monkeypatch.setenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", reviewer_auth[1])
    clean_pdf = (RECEIPTS / "portal-v1-clean.pdf").read_bytes()
    short_pdf = (RECEIPTS / "advice-v1-short-with-superseded-copy.pdf").read_bytes()
    ambiguous_pdf = (RECEIPTS / "advice-v1-two-candidates.pdf").read_bytes()
    replacement_pdf = (RECEIPTS / "counterfoil-v1-current-with-history.pdf").read_bytes()

    with TestClient(
        create_local_app(database), base_url="http://127.0.0.1", client=("127.0.0.1", 50001)
    ) as app:
        app.auth = reviewer_auth
        clean = upload(app, "synthetic-clean", clean_pdf, fields=FIELDS)
        assert clean.status_code == 201
        assert clean.json()["result"] == "checks_passed"
        assert clean.json()["expected_minor"] == clean.json()["fields"]["amount_minor"] == 49900
        assert clean.json()["fields"]["reference"] == "V1-PORT-482"
        assert "Checks passed" in app.get(f"/submissions/{clean.json()['id']}").text

        retry = upload(app, "synthetic-clean", clean_pdf, fields=FIELDS)
        assert retry.status_code == 200
        assert retry.headers["location"] == clean.headers["location"]
        assert retry.json() == clean.json() == app.get(clean.headers["location"]).json()

        reused = upload(
            app, "synthetic-reuse", clean_pdf, fields=FIELDS | {"external_registration_id": "reuse"}
        )
        assert reused.status_code == 201
        assert reused.json()["result"] == "needs_review"
        assert [item["code"] for item in reused.json()["checks"]] == ["reused_reference"]

        short = upload(app, "synthetic-short", short_pdf, fields=FIELDS)
        assert short.status_code == 201
        assert short.json()["result"] == "needs_review"
        assert [item["code"] for item in short.json()["checks"]] == ["amount_mismatch"]
        assert short.json()["fields"]["amount_minor"] == 42550
        assert short.json()["evidence"]["amount_minor"]["page"] == 2

        ambiguous = upload(app, "synthetic-ambiguous", ambiguous_pdf, fields=FIELDS)
        assert ambiguous.status_code == 201
        assert ambiguous.json()["result"] == "needs_review"
        assert [(item["code"], item["field"]) for item in ambiguous.json()["checks"]] == [
            ("missing_field", "amount_minor"),
            ("missing_field", "currency"),
            ("missing_field", "reference"),
            ("ambiguous_payment_context", None),
        ]
        assert all(value is None for value in ambiguous.json()["fields"].values())
        assert ambiguous.json()["evidence"] == {}

        original_path = short.headers["location"]
        request_body = {
            "decision": "request_replacement",
            "expected_revision": 0,
            "note": "Please upload a receipt for the full fee.",
        }
        requested = app.post(f"{original_path}/review", json=request_body)
        assert requested.status_code == 200

        replacement = app.post(
            f"{original_path}/replacements",
            headers={"Idempotency-Key": "synthetic-replacement"},
            data={"expected_revision": "1"},
            files={"receipt": ("counterfoil.pdf", replacement_pdf, "application/pdf")},
        )
        assert replacement.status_code == 201
        assert replacement.json()["result"] == "checks_passed"
        assert replacement.json()["expected_minor"] == 49900
        assert replacement.json()["fields"]["reference"] == "008591"
        replacement_path = f"/v1/submissions/{replacement.json()['id']}/review"
        pending = app.get(replacement_path).json()
        assert pending["review_state"] == "pending"
        assert pending["history"] == []

        approved = app.post(replacement_path, json={"decision": "approve", "expected_revision": 0})
        assert approved.status_code == 200
        current = app.get(replacement_path).json()
        original = app.get(f"{original_path}/review").json()
        assert original["submission"] == short.json()
        assert original["history"] == [requested.json()]
        assert original["review_state"] == "replacement_requested"
        assert original["replacements"] == [current["replaces"]]
        assert current["replaces"] == {
            "original_id": short.json()["id"],
            "replacement_id": replacement.json()["id"],
            "request_revision": 1,
        }
        assert current["history"] == [approved.json()]
        assert current["review_state"] == "approved"
