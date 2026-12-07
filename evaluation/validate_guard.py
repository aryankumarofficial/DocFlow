"""Validate the default current-payment guard on frozen synthetic layouts."""

import argparse
import json
from collections.abc import Callable
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from docflow.application.submissions import ReceiptExtraction
from docflow.infrastructure.extraction.current_payment import (
    EXTRACTOR_VERSION as M36_EXTRACTOR_VERSION,
)
from docflow.infrastructure.extraction.current_payment import (
    extract_current_receipt as extract_m36_receipt,
)
from evaluation import dataset, guard_layouts
from evaluation.baseline import dataset_bytes, describe, outcome, rate
from evaluation.dataset import FEE, FIELDS, Case
from evaluation.m34_current_payment import (
    EXTRACTOR_VERSION,
    extract_current_receipt,
)
from evaluation.scoring import Observation, page_texts, score_receipt

type Result = tuple[Case, Observation]


def evaluate(case: Case, pdf: bytes, extract: Callable[[bytes], ReceiptExtraction]) -> Result:
    extraction = extract(pdf)
    return case, score_receipt(case, page_texts(pdf), extraction.receipt, extraction.findings)


def workflow_row(layout: str, results: list[Result]) -> str:
    expected_reviews = sum(bool(case.findings) for case, _ in results)
    expected_passes = len(results) - expected_reviews
    false_passes = sum(bool(case.findings) and not obs.findings for case, obs in results)
    unnecessary_reviews = sum(not case.findings and bool(obs.findings) for case, obs in results)
    observed_reviews = sum(bool(obs.findings) for _, obs in results)
    guard_reviews = sum("ambiguous_payment_context" in obs.findings for _, obs in results)
    return (
        f"| {layout} | {len(results)} | {expected_reviews} | {expected_passes}"
        f" | {rate(false_passes, expected_reviews)}"
        f" | {rate(unnecessary_reviews, expected_passes)}"
        f" | {rate(observed_reviews, len(results))} | {rate(guard_reviews, len(results))} |"
    )


def field_row(layout: str, results: list[Result]) -> str:
    exact = [
        rate(sum(obs.fields[field].exact for _, obs in results), len(results)) for field in FIELDS
    ]
    emitted = [
        field for _, obs in results for field in obs.fields.values() if field.observed is not None
    ]
    incorrect = rate(sum(not field.exact for field in emitted), len(emitted))
    on_page = rate(sum(field.excerpt_on_page for field in emitted), len(emitted))
    supported = rate(sum(field.evidence_supports for field in emitted), len(emitted))
    return "| " + " | ".join([layout, *exact, incorrect, on_page, supported]) + " |"


def report(
    layouts: list[Result],
    regression: list[Result],
    layout_digest: str,
    regression_digest: str,
    *,
    m36: bool = False,
) -> str:
    cohorts = [
        (name, [row for row in layouts if row[0].family == name]) for name in guard_layouts.LAYOUTS
    ]
    cohorts.extend(
        [("New layouts pooled", layouts), ("Billing statement (regression)", regression)]
    )

    extractor_version = M36_EXTRACTOR_VERSION if m36 else EXTRACTOR_VERSION
    lines = [
        "# M3.6 frozen regression scoring" if m36 else "# M3.5 deterministic guard validation",
        "",
        f"Dataset `{guard_layouts.DATASET_VERSION}` has {len(layouts)} new PDFs."
        f" Frozen manifest SHA-256 `{layout_digest}`.",
        f"The {len(regression)} billing statements come from the original frozen manifest"
        f" `{regression_digest}`.",
        f"Default extractor version `{extractor_version}`, pypdf `{version('pypdf')}`."
        f" Each PDF is scored independently against `{FEE.currency} {FEE.amount_minor}`"
        " in minor units.",
        "",
        "False passes are passes among expected reviews. Unnecessary reviews are reviews among"
        " expected passes. A guard review includes `ambiguous_payment_context`.",
        "",
        "| Layout | PDFs | Expected reviews | Expected passes | False passes / expected reviews |"
        " Unnecessary reviews / expected passes | Observed reviews / PDFs | Guard reviews / PDFs |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *(workflow_row(name, results) for name, results in cohorts),
        "",
        "Exact match uses typed values including null and preserves reference case and leading"
        " zeros. Evidence counts each emitted non-null field. Support requires the correct value,"
        " an excerpt on the stated page, and a frozen supporting span within the excerpt."
        " Whitespace is collapsed for excerpt checks.",
        "",
        "| Layout | Amount exact / PDFs | Currency exact / PDFs | Reference exact / PDFs |"
        " Incorrect non-null / emitted | Excerpt on page / emitted | Supported / emitted |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *(field_row(name, results) for name, results in cohorts),
        "",
        "## New cases",
        "",
        "| PDF | Expected checks | Observed checks | Outcome agreement |",
        "|---|---|---|---|",
    ]
    for case, obs in layouts:
        match = "Yes" if outcome(case.findings) == outcome(obs.findings) else "**No**"
        lines.append(
            f"| `{case.id}` | {describe(case.findings)} | {describe(obs.findings)} | {match} |"
        )
    lines.extend(
        [
            "",
            "`labels.json` records the frozen ground truth and page excerpts."
            " `observations.json` records each expected and observed field value, emitted excerpt,"
            " and its evidence score, including for the regression cases.",
            "",
            "This evaluation covers invented text-layer PDFs, two new layouts, and one INR fee."
            " The sample provides no production accuracy estimate. Scoring excludes OCR,"
            " reference reuse, saved attempts, and reviewer decisions.",
            "",
        ]
    )
    return "\n".join(lines)


def observations(results: list[Result]) -> dict[str, object]:
    return {
        case.id: {
            "layout": case.family,
            "expected_outcome": outcome(case.findings),
            "expected_findings": case.findings,
            "outcome": outcome(obs.findings),
            "findings": obs.findings,
            "text_readable": obs.readable,
            "fields": {
                field: asdict(score) | {"exact": score.exact} for field, score in obs.fields.items()
            },
        }
        for case, obs in results
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--m3.6", dest="m36", action="store_true", help="score extractor version 5")
    args = parser.parse_args()
    output: Path = args.output_dir

    generated = [(case, case.pdf()) for case in guard_layouts.CASES]
    manifest = guard_layouts.manifest_bytes(generated)
    previous = [(case, case.pdf()) for case in dataset.CASES]
    layout_digest = sha256(manifest).hexdigest()
    regression_digest = sha256(dataset_bytes(previous)).hexdigest()
    for actual, expected in (
        (layout_digest, guard_layouts.DATASET_SHA256),
        (regression_digest, dataset.DATASET_SHA256),
    ):
        if actual != expected:
            parser.error(f"frozen dataset digest changed: expected {expected}, got {actual}")

    extract = extract_m36_receipt if args.m36 else extract_current_receipt
    layouts = [evaluate(case, pdf, extract) for case, pdf in generated]
    regression = [
        evaluate(case, pdf, extract)
        for case, pdf in previous
        if case.family in dataset.SPLITS["held-out"]
    ]
    output.mkdir(parents=True, exist_ok=True)
    for case, pdf in generated:
        (output / f"{case.id}.pdf").write_bytes(pdf)
    (output / "labels.json").write_bytes(manifest)
    (output / "observations.json").write_text(
        json.dumps(
            {"new_layouts": observations(layouts), "regression": observations(regression)},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (output / "report.md").write_text(
        report(layouts, regression, layout_digest, regression_digest, m36=args.m36),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
