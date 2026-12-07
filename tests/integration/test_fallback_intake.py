import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL

from docflow.infrastructure.extraction.fallback import ExtractionProvider, FakeExtractionProvider
from docflow.main import create_app
from tests.integration.test_submissions import FIELDS, upload
from tests.synthetic import pdf_bytes

MATCH = ("Amount paid: INR 499.00", "Payment reference: 0005678")


@pytest.mark.parametrize(
    "pages",
    [
        (MATCH, ("Paid total: INR 349.00",)),
        (MATCH, ("Transaction reference: 0009876",)),
        (("Prior payment", *MATCH),),
    ],
    ids=["conflicting-amount", "conflicting-reference", "historical-payment"],
)
def test_opt_in_routes_complete_unsafe_receipts_to_saved_review(
    database: URL, pages: tuple[tuple[str, ...], ...]
) -> None:
    provider = AsyncMock(spec=ExtractionProvider)
    pdf = pdf_bytes(*pages)
    with TestClient(create_app(database)) as client:
        off = upload(client, str(uuid4()), pdf)
        assert off.status_code == 201
        assert off.json()["result"] == "checks_passed"
        assert off.json()["fields"] == {
            "amount_minor": 49900,
            "currency": "INR",
            "reference": "0005678",
            "paid_on": None,
        }

    with TestClient(create_app(database, fallback_provider=provider)) as client:
        on = upload(client, str(uuid4()), pdf)
        assert on.status_code == 201
        body = on.json()
        assert body["result"] == "needs_review"
        assert body["fields"] == dict.fromkeys(("amount_minor", "currency", "reference", "paid_on"))
        assert body["evidence"] == {}
        assert [check["code"] for check in body["checks"]] == [
            "missing_field",
            "missing_field",
            "missing_field",
            "ambiguous_payment_context",
        ]
        assert client.get(on.headers["location"]).json() == body
        assert (
            "conflicting or historical payment details"
            in client.get(f"/submissions/{body['id']}").text
        )
    provider.extract.assert_not_awaited()


@pytest.mark.parametrize("mode", ["provider-error", "timeout", "malformed"])
def test_failed_fallback_saves_review_and_replay_skips_provider(database: URL, mode: str) -> None:
    async def wait_for_cancellation(*args: object) -> None:
        await asyncio.Event().wait()

    provider = AsyncMock(spec=ExtractionProvider)
    if mode == "provider-error":
        provider.extract.side_effect = ConnectionError("synthetic adapter error")
    elif mode == "timeout":
        provider.extract.side_effect = wait_for_cancellation
    else:
        provider.extract.return_value = {"decision": "checks_passed"}
    pdf = pdf_bytes(("Amount paid: INR 499.00", "Transaction reference: 000777"))
    key = str(uuid4())

    with TestClient(create_app(database, fallback_provider=provider)) as client:
        first = upload(client, key, pdf)
        assert first.status_code == 201
        body = first.json()
        assert body["result"] == "needs_review"
        assert body["fields"]["reference"] is None
        assert [check["code"] for check in body["checks"]] == [
            "missing_field",
            "extraction_fallback_failed",
        ]
        assert "synthetic adapter error" not in first.text
        assert client.get(first.headers["location"]).json() == body
        replay = upload(client, key, pdf)
        assert replay.status_code == 200
        assert replay.json() == body
    provider.extract.assert_awaited_once()


def test_recovered_candidates_still_run_fee_and_reuse_checks(database: URL) -> None:
    short = "Paid total: INR 349.00"
    reference = "Transaction reference: 000Claim"
    fake = FakeExtractionProvider(
        {
            "amount_minor": {"value": 34900, "evidence": {"page": 1, "snippet": short}},
            "currency": None,
            "reference": {"value": "000Claim", "evidence": {"page": 1, "snippet": reference}},
        }
    )

    with TestClient(create_app(database, fallback_provider=fake)) as client:
        complete = upload(
            client,
            str(uuid4()),
            pdf_bytes(("Amount paid: INR 499.00", "Payment reference: 000Claim")),
        )
        assert complete.status_code == 201
        assert complete.json()["result"] == "checks_passed"
        other = upload(
            client,
            str(uuid4()),
            pdf_bytes((short, "Currency: INR", reference)),
            fields={**FIELDS, "external_registration_id": "SYNTH-002"},
        )
        assert other.status_code == 201
        body = other.json()
        assert body["fields"]["reference"] == "000Claim"
        assert body["result"] == "needs_review"
        assert [check["code"] for check in body["checks"]] == [
            "amount_mismatch",
            "reused_reference",
        ]
