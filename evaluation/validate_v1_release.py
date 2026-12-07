"""Reproduce the frozen deterministic V1 release check through the intake API."""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from docflow.domain.registration import Evidence
from docflow.infrastructure.extraction.current_payment import EXTRACTOR_VERSION
from docflow.main import create_app
from evaluation.scoring import page_texts, score_field
from tests.conftest import migrate, temporary_database
from tests.integration.test_submissions import FIELDS as REGISTRATION
from tests.integration.test_submissions import upload

DATASET = Path(__file__).with_name("v1_release")
LABELS_SHA256 = "c1e34aa1af89a2cd6e094a2a40dc5403d5ababdd7aceba8b953ca0178c1db715"


def observe(
    client: TestClient, case: dict[str, Any], pdf: bytes, fee: dict[str, Any]
) -> dict[str, Any]:
    response = upload(
        client, str(uuid4()), pdf, fields=REGISTRATION | {"external_registration_id": case["id"]}
    )
    result: dict[str, Any] = {"id": case["id"], "http_status": response.status_code}
    if response.status_code != 201:
        return result | {"outcome": "failed", "discrepancies": ["Upload did not create a result"]}

    body = response.json()
    fields, evidence = body["fields"], body["evidence"]
    findings = [
        f"{item['code']}/{item['field']}" if item["field"] else item["code"]
        for item in body["checks"]
    ]
    pages = page_texts(pdf)
    supported = {
        field: score_field(
            case["fields"][field],
            fields[field],
            Evidence(**span),
            tuple(Evidence(**anchor) for anchor in case["evidence"].get(field, ())),
            pages,
        ).evidence_supports
        for field, span in evidence.items()
    }
    saved = client.get(response.headers["location"])
    comparisons = {
        "outcome": body["result"] == case["outcome"],
        "fields": fields == case["fields"],
        "evidence": evidence.keys() == case["evidence"].keys() and all(supported.values()),
        "findings": findings == case["findings"],
        "server fee": (
            body["workflow"],
            body["config_version"],
            body["expected_minor"],
            body["expected_currency"],
        )
        == (fee["workflow"], fee["version"], fee["amount_minor"], fee["currency"]),
        "saved result": saved.status_code == 200 and saved.json() == body,
    }
    return result | {
        "outcome": body["result"],
        "fields": fields,
        "evidence": evidence,
        "supported_evidence": supported,
        "findings": findings,
        "discrepancies": [label for label, matches in comparisons.items() if not matches],
        "false_pass": body["result"] == "checks_passed"
        and not all(comparisons[key] for key in ("outcome", "fields", "evidence")),
        "unnecessary_review": body["result"] == "needs_review"
        and case["outcome"] == "checks_passed",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not os.environ.get("TEST_DATABASE_URL"):
        parser.error("TEST_DATABASE_URL must point to a disposable PostgreSQL test database.")

    labels = (DATASET / "labels.json").read_bytes()
    if sha256(labels).hexdigest() != LABELS_SHA256:
        raise SystemExit("Frozen release labels changed.")
    if EXTRACTOR_VERSION != 5:
        raise SystemExit("The frozen release check uses deterministic extractor version 5.")
    manifest = json.loads(labels)
    documents = []
    for case in manifest["cases"]:
        pdf = (DATASET / case["filename"]).read_bytes()
        if sha256(pdf).hexdigest() != case["pdf_sha256"]:
            raise SystemExit(f"Frozen receipt changed: {case['id']}")
        documents.append((case, pdf))

    with temporary_database() as database:
        migrate(database)
        with TestClient(create_app(database)) as client:
            results = [observe(client, case, pdf, manifest["fee"]) for case, pdf in documents]

    report = json.dumps(results, indent=2) + "\n"
    with args.output.open("x", encoding="utf-8") as output:
        output.write(report)
    if any(result["discrepancies"] for result in results):
        raise SystemExit(f"V1 release check failed. See {args.output}")
    if results != json.loads((DATASET / "observations.json").read_bytes()):
        raise SystemExit(f"Results differ from the recorded observations. See {args.output}")
    print(f"{len(results)} results match the frozen labels and recorded observations.")


if __name__ == "__main__":
    main()
