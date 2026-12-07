import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from pypdf.generic import DictionaryObject, NameObject, NumberObject

from docflow.domain.registration import Evidence
from evaluation.baseline import dataset_bytes, main, rate, report_split
from evaluation.dataset import CASES, DATASET_SHA256, FIELDS, SPLITS
from evaluation.scoring import FieldScore, Observation, contains_excerpt, page_texts, score_field

ROOT = Path(__file__).resolve().parents[2]


def test_frozen_pdfs_and_labels_are_reproducible_and_split_by_family() -> None:
    generated = [(case, case.pdf()) for case in CASES]
    manifest = dataset_bytes(generated)
    assert sha256(manifest).hexdigest() == DATASET_SHA256
    assert dataset_bytes([(case, case.pdf()) for case in CASES]) == manifest

    assert len({case.id for case in CASES}) == len(CASES) == 18
    assert set(SPLITS["development"]).isdisjoint(SPLITS["held-out"])
    assert {case.family for case in CASES} == set(SPLITS["development"] + SPLITS["held-out"])
    demo_pdfs = {path.read_bytes() for path in (ROOT / "src/docflow/web/samples").glob("*.pdf")}
    assert demo_pdfs
    for case, pdf in generated:
        assert pdf not in demo_pdfs
        pages = page_texts(pdf)
        if case.raster:
            reader = PdfReader(BytesIO(pdf))
            resources = reader.pages[0]["/Resources"]
            assert isinstance(resources, DictionaryObject)
            xobjects = resources["/XObject"]
            assert isinstance(xobjects, DictionaryObject)
            image = xobjects["/Sample"]
            assert isinstance(image, DictionaryObject)
            subtype = image["/Subtype"]
            width, height = image["/Width"], image["/Height"]
            assert isinstance(subtype, NameObject) and subtype == "/Image"
            assert isinstance(width, NumberObject) and width > 2
            assert isinstance(height, NumberObject) and height > 2
            assert pages == ("",)
        assert any(page.strip() for page in pages) == case.expected.readable
        for field in FIELDS:
            anchors = case.expected.evidence.get(field, ())
            assert bool(anchors) == (getattr(case.expected, field) is not None)
            for anchor in anchors:
                assert 1 <= anchor.page <= len(pages)
                assert contains_excerpt(pages[anchor.page - 1], anchor.snippet)


@pytest.mark.parametrize(
    ("expected", "observed", "evidence", "exact", "on_page", "supported"),
    [
        (49900, 49900, Evidence(2, "Amount paid\n499.00"), True, True, True),
        (49900, 49900, Evidence(2, "Ledger Amount paid 499.00"), True, True, True),
        (49900, 49900, Evidence(1, "Amount paid 499.00"), True, True, False),
        (49900, 49900, Evidence(2, "Amount due 499.00"), True, True, False),
        (49900, 49900, Evidence(2, "Amount paid 99.00"), True, False, False),
        (49900, 49900, Evidence(2, "499.00"), True, True, False),
        (49900, 49900, Evidence(0, "Amount paid 499.00"), True, False, False),
        (49900, 49900, Evidence(3, "Amount paid 499.00"), True, False, False),
        (49900, 49900, None, True, False, False),
        (49900, 4900, Evidence(2, "Amount paid 499.00"), False, True, False),
        (None, 49900, Evidence(2, "Amount paid 499.00"), False, True, False),
        (None, None, None, True, False, False),
    ],
)
def test_evidence_must_be_on_its_page_and_support_the_exact_value(
    expected: int | None,
    observed: int | None,
    evidence: Evidence | None,
    exact: bool,
    on_page: bool,
    supported: bool,
) -> None:
    pages = ("Historical Amount paid 499.00", "Amount due 499.00\nLedger\nAmount paid\n499.00")
    anchors = (Evidence(2, "Amount paid\n499.00"),) if expected is not None else ()
    field = score_field(expected, observed, evidence, anchors, pages)
    assert (field.exact, field.excerpt_on_page, field.evidence_supports) == (
        exact,
        on_page,
        supported,
    )


def test_reference_preserves_leading_zeros_and_requires_payment_context() -> None:
    pages = ("Order ID: 0009\nPayment reference: 0009",)
    anchors = (Evidence(1, "Payment reference: 0009"),)
    wrong_label = score_field("0009", "0009", Evidence(1, "Order ID: 0009"), anchors, pages)
    assert wrong_label.exact and wrong_label.excerpt_on_page and not wrong_label.evidence_supports
    shortened = score_field("0009", "9", anchors[0], anchors, pages)
    assert not shortened.exact and not shortened.evidence_supports
    assert rate(0, 0) == "0/0 (n/a)"


def test_report_uses_distinct_denominators_for_abstentions_and_incorrect_values() -> None:
    results = [
        (
            CASES[0],
            Observation(
                True,
                (),
                {
                    "amount_minor": FieldScore(49900, None, None, False, False),
                    "currency": FieldScore("INR", "INR", Evidence(1, "Currency: INR"), True, True),
                    "reference": FieldScore("0009", "0008", None, False, False),
                },
            ),
        ),
        (
            CASES[1],
            Observation(
                True,
                (),
                {
                    "amount_minor": FieldScore(34950, 49900, None, False, False),
                    "currency": FieldScore("INR", None, None, False, False),
                    "reference": FieldScore("PORT-702", "PORT-702", None, False, False),
                },
            ),
        ),
        (
            CASES[2],
            Observation(
                True,
                ("missing_field/reference",),
                {
                    "amount_minor": FieldScore(49900, 49900, None, False, False),
                    "currency": FieldScore("INR", "INR", None, False, False),
                    "reference": FieldScore(None, None, None, False, False),
                },
            ),
        ),
    ]
    report = "\n".join(report_split("development", results))
    assert "| amount_minor | 3/3 (100.0%) | 1/3 (33.3%) | 2/3 (66.7%) | 1/2 (50.0%)" in report
    assert " | 1/3 (33.3%) | 0/2 (0.0%) | 0/2 (0.0%) |" in report
    assert "Manual review expected 2/3 (66.7%) and observed 1/3 (33.3%)" in report
    assert "Checks passed among expected manual reviews 1/2 (50.0%)" in report


def test_evaluation_command_writes_complete_split_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["evaluation.baseline", "--output-dir", str(tmp_path)])
    main()

    labels = json.loads((tmp_path / "labels.json").read_text())
    observations = json.loads((tmp_path / "observations.json").read_text())
    assert {label["id"] for label in labels["cases"]} == observations.keys()
    assert len(list(tmp_path.glob("*.pdf"))) == 18
    assert {field for row in observations.values() for field in row["fields"]} == set(FIELDS)

    report = (tmp_path / "report.md").read_text()
    development, held_out = report.split("## Held-out\n")
    assert "## Development\n" in development
    assert "10 PDFs across 2 layout families" in development
    assert "8 PDFs across 1 layout family" in held_out
    for label in labels["cases"]:
        expected = development if label["split"] == "development" else held_out
        assert f"| {label['id']} |" in expected
