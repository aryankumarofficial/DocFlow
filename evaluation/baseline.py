"""Regenerate and score the DocFlow M3.1 deterministic baseline."""

import argparse
import json
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from docflow.infrastructure.extraction.pdf import EXTRACTOR_VERSION
from evaluation.dataset import CASES, DATASET_SHA256, DATASET_VERSION, FEE, FIELDS, SPLITS, Case
from evaluation.scoring import Observation, observe


def dataset_bytes(generated: list[tuple[Case, bytes]]) -> bytes:
    manifest = {
        "version": DATASET_VERSION,
        "fee": asdict(FEE),
        "splits": SPLITS,
        "cases": [case.label(pdf) for case, pdf in generated],
    }
    return (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")


def rate(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.1%})" if total else f"{count}/{total} (n/a)"


def outcome(findings: tuple[str, ...]) -> str:
    return "needs_review" if findings else "checks_passed"


def describe(findings: tuple[str, ...]) -> str:
    reasons = ", ".join(findings)
    return f"{outcome(findings)} ({reasons})" if reasons else outcome(findings)


def report_split(split: str, results: list[tuple[Case, Observation]]) -> list[str]:
    total = len(results)
    families = ", ".join(SPLITS[split])
    family_count = len(SPLITS[split])
    family_label = "layout family" if family_count == 1 else "layout families"
    expected_review = sum(bool(case.findings) for case, _ in results)
    observed_review = sum(bool(observation.findings) for _, observation in results)
    outcomes_match = sum(
        outcome(case.findings) == outcome(observation.findings) for case, observation in results
    )
    findings_match = sum(
        sorted(case.findings) == sorted(observation.findings) for case, observation in results
    )
    false_passes = sum(
        bool(case.findings) and not observation.findings for case, observation in results
    )
    lines = [
        f"## {split.capitalize()}",
        "",
        f"{total} PDFs across {family_count} {family_label} ({families}).",
        "",
        f"- Manual review expected {rate(expected_review, total)}"
        f" and observed {rate(observed_review, total)}.",
        f"- Outcome agreement {rate(outcomes_match, total)}."
        f" Finding agreement (code and field) {rate(findings_match, total)}.",
        f"- Checks passed among expected manual reviews {rate(false_passes, expected_review)}.",
        "",
        "| Field | Gold non-null | Exact match | Coverage | Incorrect non-null / emitted"
        " | Incorrect non-null / PDFs | Excerpt on page | Evidence supports value |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for field in FIELDS:
        scores = [observation.fields[field] for _, observation in results]
        non_null = [score for score in scores if score.observed is not None]
        incorrect = sum(not score.exact for score in non_null)
        cells = [
            field,
            rate(sum(score.expected is not None for score in scores), total),
            rate(sum(score.exact for score in scores), total),
            rate(len(non_null), total),
            rate(incorrect, len(non_null)),
            rate(incorrect, total),
            rate(sum(score.excerpt_on_page for score in non_null), len(non_null)),
            rate(sum(score.evidence_supports for score in non_null), len(non_null)),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "| PDF | Expected checks | Observed checks |", "|---|---|---|"]
    for case, observation in results:
        lines.append(
            f"| {case.id} | {describe(case.findings)} | {describe(observation.findings)} |"
        )
    return lines + [""]


def report(results: list[tuple[Case, Observation]], digest: str) -> str:
    lines = [
        "# M3.1 deterministic extraction baseline",
        "",
        f"Dataset `{DATASET_VERSION}` contains {len(results)} synthetic PDFs."
        f" Manifest SHA-256 `{digest}`.",
        f"Extractor version `{EXTRACTOR_VERSION}` with pypdf `{version('pypdf')}`."
        f" Each document is checked in isolation against `{FEE.currency} {FEE.amount_minor}`"
        " in minor units.",
        "",
        "Exact match includes nulls and compares the typed values as emitted, preserving"
        " leading zeros. Coverage counts non-null predictions over all PDFs in that split."
        " Incorrect non-null includes predictions on null labels and wrong non-null values."
        " Evidence rates use emitted non-null predictions as their denominator. Evidence support"
        " requires a correct value, a contiguous excerpt on the stated one-based page, and an"
        " annotated supporting span on that page. Whitespace is collapsed for excerpt checks."
        " Check agreement compares the outcome and, separately, the finding codes and fields.",
        "",
        "This small synthetic set measures text-layer extraction only. Image-only scans have null"
        " labels in this protocol. Amounts use two decimal places when fractional minor units"
        " are needed. Dates, cross-submission checks, and human decisions are outside the score.",
        "",
    ]
    for split, families in SPLITS.items():
        lines.extend(
            report_split(split, [(case, obs) for case, obs in results if case.family in families])
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    output: Path = parser.parse_args().output_dir

    generated = [(case, case.pdf()) for case in CASES]
    manifest = dataset_bytes(generated)
    digest = sha256(manifest).hexdigest()
    if digest != DATASET_SHA256:
        parser.error(f"frozen dataset digest changed: expected {DATASET_SHA256}, got {digest}")

    results = [(case, observe(case, pdf)) for case, pdf in generated]
    output.mkdir(parents=True, exist_ok=True)
    for case, pdf in generated:
        (output / f"{case.id}.pdf").write_bytes(pdf)
    (output / "labels.json").write_bytes(manifest)
    observations = {
        case.id: {
            "outcome": outcome(observation.findings),
            "findings": observation.findings,
            "text_readable": observation.readable,
            "fields": {
                field: asdict(score) | {"exact": score.exact}
                for field, score in observation.fields.items()
            },
        }
        for case, observation in results
    }
    (output / "observations.json").write_text(
        json.dumps(observations, indent=2) + "\n", encoding="utf-8"
    )
    markdown = report(results, digest)
    (output / "report.md").write_bytes(markdown.encode("utf-8"))
    print(markdown, end="")


if __name__ == "__main__":
    main()
