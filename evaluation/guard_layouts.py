"""Frozen M3.5 synthetic layouts and hand-authored current-payment labels."""

import json
from dataclasses import asdict
from hashlib import sha256

from docflow.domain.registration import Evidence
from evaluation.dataset import FEE, FIELDS, Case, GroundTruth, labels

DATASET_VERSION = "m3.5-v1"
DATASET_SHA256 = "9f635b5ac611277cdd89de11c4320b44a7809648419f1afff0cae54184c67060"
LAYOUTS = ("cashier-counterfoil", "remittance-advice")
AMBIGUOUS_FINDINGS = (
    "missing_field/amount_minor",
    "missing_field/currency",
    "missing_field/reference",
    "ambiguous_payment_context",
)


def counterfoil(name: str, panels: tuple[str, ...], expected: GroundTruth, *findings: str) -> Case:
    return Case(
        f"counterfoil-{name}",
        "cashier-counterfoil",
        (("SYNTHETIC CASHIER COUNTERFOIL", "ISSUED AT WINDOW 04", "", *panels, "Cashier copy"),),
        expected,
        findings,
    )


def advice(
    name: str,
    cover: tuple[str, ...],
    entries: tuple[str, ...],
    expected: GroundTruth,
    *findings: str,
) -> Case:
    return Case(
        f"advice-{name}",
        "remittance-advice",
        (
            ("SYNTHETIC REMITTANCE ADVICE", "TRANSMITTAL / 1 OF 2", *cover),
            ("ITEM DETAIL / 2 OF 2", "", *entries, "End of advice"),
        ),
        expected,
        findings,
    )


CASES = (
    counterfoil(
        "clear",
        (
            "[ WINDOW RECEIPT / STUB 31 ]",
            "Amount paid: INR 499.00",
            "Payment reference: 000951",
            "Counter number: 04",
        ),
        labels(
            (49900, Evidence(1, "Amount paid: INR 499.00")),
            ("INR", Evidence(1, "Amount paid: INR 499.00")),
            ("000951", Evidence(1, "Payment reference: 000951")),
        ),
    ),
    counterfoil(
        "with-archive",
        (
            "PRIOR TRANSACTIONS / DETACH BEFORE FILING",
            "Amount paid: INR 299.00",
            "Payment reference: 000941",
            "----------------------------------------",
            "CURRENT TRANSACTION / STUB 32",
            "Funds received [INR 499.00]",
            "Trace number [000952]",
        ),
        labels(
            (49900, Evidence(1, "Funds received [INR 499.00]")),
            ("INR", Evidence(1, "Funds received [INR 499.00]")),
            ("000952", Evidence(1, "Trace number [000952]")),
        ),
    ),
    counterfoil(
        "split-stubs",
        (
            "[ STUB A / SLIP 33A / AMOUNT COPY ]",
            "Amount paid: INR 499.00",
            "----------------------------------------",
            "[ STUB B / SLIP 33B / TRACE COPY ]",
            "Payment reference: 000953",
            "The stubs above belong to different payments.",
        ),
        labels(),
        *AMBIGUOUS_FINDINGS,
    ),
    counterfoil(
        "eur",
        (
            "[ FOREIGN CURRENCY WINDOW / STUB 34 ]",
            "Amount paid: 45.75",
            "Currency: EUR",
            "Payment reference: Fx-0954",
        ),
        labels(
            (4575, Evidence(1, "Amount paid: 45.75")),
            ("EUR", Evidence(1, "Currency: EUR")),
            ("Fx-0954", Evidence(1, "Payment reference: Fx-0954")),
        ),
        "currency_mismatch/currency",
    ),
    advice(
        "clear",
        ("Dispatch: 51", "One item applied to this submission. See page 2."),
        (
            "Item 51A / Applied",
            "Amount paid: INR 499.00",
            "Payment reference: Rem-0955",
        ),
        labels(
            (49900, Evidence(2, "Amount paid: INR 499.00")),
            ("INR", Evidence(2, "Amount paid: INR 499.00")),
            ("Rem-0955", Evidence(2, "Payment reference: Rem-0955")),
        ),
    ),
    advice(
        "with-prior-dispatch",
        (
            "Dispatch: 52",
            "Prior payment / dispatch 42 shown for reconciliation",
            "Amount paid: INR 299.00",
            "Payment reference: Rem-0942",
        ),
        (
            "Current payment / item 52A applied to this submission",
            "Amount paid: INR 499.00",
            "Payment reference: Rem-0956",
        ),
        labels(
            (49900, Evidence(2, "Amount paid: INR 499.00")),
            ("INR", Evidence(2, "Amount paid: INR 499.00")),
            ("Rem-0956", Evidence(2, "Payment reference: Rem-0956")),
        ),
    ),
    advice(
        "competing-items",
        ("Dispatch: 53", "Two candidate items. Application to this submission is unresolved."),
        (
            "Item 53A / Candidate",
            "Amount paid: INR 499.00",
            "Payment reference: Rem-0957",
            "",
            "Item 53B / Candidate",
            "Applied funds [USD 62.00]    Settlement trace [Rem-0958]",
        ),
        labels(),
        *AMBIGUOUS_FINDINGS,
    ),
    advice(
        "short-with-file-copy",
        (
            "Dispatch: 54",
            "File copy / dispatch 44 (superseded)",
            "Amount paid: INR 499.00",
            "Payment reference: Rem-0944",
        ),
        (
            "Item 54A / Applied to this submission",
            "Applied funds [INR 349.00]    Settlement trace [Rem-0959]",
        ),
        labels(
            (34900, Evidence(2, "Applied funds [INR 349.00]")),
            ("INR", Evidence(2, "Applied funds [INR 349.00]")),
            ("Rem-0959", Evidence(2, "Settlement trace [Rem-0959]")),
        ),
        "amount_mismatch/amount_minor",
    ),
)


def manifest_bytes(generated: list[tuple[Case, bytes]]) -> bytes:
    manifest = {
        "version": DATASET_VERSION,
        "fee": asdict(FEE),
        "layouts": LAYOUTS,
        "cases": [
            {
                "id": case.id,
                "family": case.family,
                "pdf_sha256": sha256(pdf).hexdigest(),
                "fields": {field: getattr(case.expected, field) for field in FIELDS},
                "evidence": {
                    field: [asdict(span) for span in case.expected.evidence.get(field, ())]
                    for field in FIELDS
                },
                "text_readable": case.expected.readable,
                "expected_outcome": ("needs_review" if case.findings else "checks_passed"),
                "expected_findings": case.findings,
            }
            for case, pdf in generated
        ],
    }
    return (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
