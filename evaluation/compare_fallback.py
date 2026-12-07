"""Run the frozen M3.1 held-out comparison for the M3.2 fallback."""

import argparse
import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from docflow.domain.registration import EvidenceField
from docflow.infrastructure.extraction.fallback import FALLBACK_EXTRACTOR_VERSION, ReceiptFallback
from docflow.infrastructure.extraction.pdf import EXTRACTOR_VERSION, extract_receipt
from evaluation.baseline import dataset_bytes, describe, outcome, rate
from evaluation.dataset import CASES, DATASET_SHA256, DATASET_VERSION, FEE, FIELDS, SPLITS, Case
from evaluation.mock_provider import MockProvider
from evaluation.scoring import FieldScore, Observation, page_texts, score_receipt


@dataclass(frozen=True)
class Run:
    observation: Observation
    provider_calls: int


@dataclass(frozen=True)
class Comparison:
    case: Case
    rules: Run
    abstain: Run
    mock: Run

    def runs(self) -> tuple[Run, Run, Run]:
        return self.rules, self.abstain, self.mock

    @property
    def guard_triggered(self) -> bool:
        return "ambiguous_payment_context" in self.abstain.observation.findings

    @property
    def recovered(self) -> tuple[EvidenceField, ...]:
        return tuple(
            field
            for field in FIELDS
            if self.abstain.observation.fields[field].observed is None
            and self.mock.observation.fields[field].observed is not None
        )


ARMS = (
    ("rules", "Rules-only"),
    ("abstain", "Opt-in, abstaining"),
    ("mock", "Opt-in, mock"),
)


def compare(case: Case, pdf: bytes) -> Comparison:
    abstaining_provider = MockProvider(abstain=True)
    mock_provider = MockProvider()
    receipt = extract_receipt(pdf)
    abstain = ReceiptFallback(abstaining_provider)(pdf)
    mock = ReceiptFallback(mock_provider)(pdf)
    pages = page_texts(pdf)
    return Comparison(
        case,
        Run(score_receipt(case, pages, receipt), 0),
        Run(
            score_receipt(case, pages, abstain.receipt, abstain.findings),
            abstaining_provider.calls,
        ),
        Run(score_receipt(case, pages, mock.receipt, mock.findings), mock_provider.calls),
    )


def field_cell(score: FieldScore) -> str:
    value = "null" if score.observed is None else str(score.observed)
    match = "exact" if score.exact else "wrong"
    if score.evidence is None:
        return f"`{value}` ({match})"
    evidence = score.evidence
    quote = " / ".join(evidence.snippet.splitlines())
    location = "on page" if score.excerpt_on_page else "off page"
    support = "supports value" if score.evidence_supports else "unsupported in context"
    return f"`{value}` ({match}) · p. {evidence.page} `{quote}` · {location}, {support}"


def report(comparisons: list[Comparison], digest: str) -> str:
    total = len(comparisons)
    expected_review = sum(bool(row.case.findings) for row in comparisons)
    lines = [
        "# M3.3 held-out mock comparison",
        "",
        f"Dataset `{DATASET_VERSION}`, manifest SHA-256 `{digest}`.",
        f"{total} held-out billing statements, each checked in isolation against"
        f" `{FEE.currency} {FEE.amount_minor}` in minor units.",
        f"Rules-only extractor version `{EXTRACTOR_VERSION}`, opt-in version"
        f" `{FALLBACK_EXTRACTOR_VERSION}`, pypdf `{version('pypdf')}`.",
        "",
        "The abstaining provider returns three null candidates. Both opt-in arms run the"
        " same context guard. Rules-only → abstaining isolates the guard. Abstaining → mock"
        " isolates accepted mock candidates. The mock reads only the adapter's page text"
        " using the documented M3.2 alternate labels and cites the original lines.",
        "",
        "Exact match includes nulls and preserves reference case and leading zeros."
        " Evidence supports a value when the value is correct and the excerpt is on the"
        " stated page and contains a frozen supporting span. Incorrect non-null covers"
        " wrong values and emissions where the label is null.",
        "",
        "## Field results",
        "",
        "| Path | Field | Exact match / PDFs | Incorrect non-null / emitted |"
        " Incorrect non-null / PDFs | Excerpt on page / emitted |"
        " Evidence supports value / emitted |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]

    workflow = [
        "",
        "## Workflow results",
        "",
        f"Expected manual review for {rate(expected_review, total)}.",
        f"The guard triggered on {sum(row.guard_triggered for row in comparisons)} of"
        f" {total} PDFs. The mock recovered {sum(len(row.recovered) for row in comparisons)}"
        " fields.",
        "",
        "| Path | Manual review / PDFs | Outcome agreement | Finding agreement"
        " (code and field) | False passes / expected reviews | Provider calls |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for index, (_, name) in enumerate(ARMS):
        runs = [row.runs()[index] for row in comparisons]
        for field in FIELDS:
            scores = [run.observation.fields[field] for run in runs]
            emitted = [score for score in scores if score.observed is not None]
            incorrect = sum(not score.exact for score in emitted)
            lines.append(
                f"| {name} | {field} | {rate(sum(score.exact for score in scores), total)}"
                f" | {rate(incorrect, len(emitted))} | {rate(incorrect, total)}"
                f" | {rate(sum(score.excerpt_on_page for score in emitted), len(emitted))}"
                f" | {rate(sum(score.evidence_supports for score in emitted), len(emitted))} |"
            )
        observed = [run.observation.findings for run in runs]
        expected = [row.case.findings for row in comparisons]
        pairs = list(zip(expected, observed, strict=True))
        agreements = sum(bool(gold) == bool(actual) for gold, actual in pairs)
        findings_match = sum(sorted(gold) == sorted(actual) for gold, actual in pairs)
        false_passes = sum(bool(gold) and not actual for gold, actual in pairs)
        workflow.append(
            f"| {name} | {rate(sum(map(bool, observed)), total)} | {rate(agreements, total)}"
            f" | {rate(findings_match, total)} | {rate(false_passes, expected_review)}"
            f" | {sum(run.provider_calls for run in runs)} |"
        )

    lines.extend(workflow)
    lines.extend(["", "### Baseline false passes", ""])
    for row in comparisons:
        if row.case.findings and not row.rules.observation.findings:
            lines.append(
                f"- `{row.case.id}` incorrectly passes rules-only. The abstaining path gives"
                f" **{outcome(row.abstain.observation.findings)}** and the mock path gives"
                f" **{outcome(row.mock.observation.findings)}**"
                f" ({row.mock.provider_calls} mock calls)."
            )

    regressions = []
    unresolved = []
    for row in comparisons:
        rules, mock = row.rules.observation, row.mock.observation
        for field in FIELDS:
            before, after = rules.fields[field], mock.fields[field]
            if before.exact and not after.exact:
                source = "the context guard" if row.guard_triggered else "the mock path"
                regressions.append(
                    f"- `{row.case.id}` loses exact match on `{field}` under {source}"
                    f" ({before.observed} → {after.observed})."
                )
            if before.evidence_supports and not after.evidence_supports:
                regressions.append(f"- `{row.case.id}` loses supporting evidence for `{field}`.")
        if bool(row.case.findings) != bool(mock.findings):
            if bool(row.case.findings) == bool(rules.findings):
                regressions.append(
                    f"- `{row.case.id}` changes from the expected {outcome(rules.findings)} to"
                    f" {outcome(mock.findings)}."
                )
            else:
                unresolved.append(
                    f"- `{row.case.id}` still returns {outcome(mock.findings)} against expected"
                    f" {outcome(row.case.findings)}."
                )
        if sorted(row.case.findings) == sorted(rules.findings) != sorted(mock.findings):
            regressions.append(f"- `{row.case.id}` loses exact finding agreement in the mock path.")

    lines.extend(["", "### Regressions", ""])
    lines.extend(
        regressions or ["No case lost field exactness, evidence support, or workflow agreement."]
    )
    lines.extend(["", "### Unresolved outcome mismatches", ""])
    lines.extend(unresolved or ["All baseline outcome mismatches were resolved."])
    lines.extend(["", "## Per-case results"])
    for row in comparisons:
        lines.extend(
            [
                "",
                f"### {row.case.id}",
                "",
                f"- Expected checks · {describe(row.case.findings)}",
                *(
                    f"- {name} · {describe(run.observation.findings)}"
                    f" · {run.provider_calls} provider "
                    f"{'call' if run.provider_calls == 1 else 'calls'}"
                    for (_, name), run in zip(ARMS, row.runs(), strict=True)
                ),
                f"- Context guard triggered · {'yes' if row.guard_triggered else 'no'}",
                f"- Mock-recovered fields · {', '.join(row.recovered) or 'none'}",
                "",
                "| Field | Frozen label | Rules-only | Opt-in, abstaining | Opt-in, mock |",
                "|---|---|---|---|---|",
            ]
        )
        for field in FIELDS:
            expected_value = row.rules.observation.fields[field].expected
            label = "null" if expected_value is None else expected_value
            cells = [field_cell(run.observation.fields[field]) for run in row.runs()]
            lines.append(f"| {field} | `{label}` | " + " | ".join(cells) + " |")

    lines.extend(
        [
            "",
            "## Limits",
            "",
            "The comparison measures when the guard and the provider are reached, what"
            " candidate evidence the extractor accepts, and how fee checks behave on this"
            " frozen synthetic text-layer split. The mock shares"
            " the application's label grammar. It cannot estimate a hosted model's ability"
            " to find evidence, handle unseen layouts, resist malicious text, or meet latency"
            " and cost targets. The run uses one fixed fee and independent submissions."
            " It excludes OCR, reference reuse across submissions, persistence, and human"
            " decisions. Provider counts measure local double invocations.",
            "",
        ]
    )
    return "\n".join(lines)


def observations(row: Comparison) -> dict[str, object]:
    return {
        "expected_outcome": outcome(row.case.findings),
        "expected_findings": row.case.findings,
        "context_guard_triggered": row.guard_triggered,
        "mock_recovered": row.recovered,
        **{
            key: {
                "provider_calls": run.provider_calls,
                "outcome": outcome(run.observation.findings),
                "findings": run.observation.findings,
                "text_readable": run.observation.readable,
                "fields": {
                    field: asdict(score) | {"exact": score.exact}
                    for field, score in run.observation.fields.items()
                },
            }
            for (key, _), run in zip(ARMS, row.runs(), strict=True)
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    output: Path = parser.parse_args().output_dir

    generated = [(case, case.pdf()) for case in CASES]
    digest = sha256(dataset_bytes(generated)).hexdigest()
    if digest != DATASET_SHA256:
        parser.error(f"frozen dataset digest changed: expected {DATASET_SHA256}, got {digest}")

    comparisons = [
        compare(case, pdf) for case, pdf in generated if case.family in SPLITS["held-out"]
    ]
    output.mkdir(parents=True, exist_ok=True)
    (output / "observations.json").write_text(
        json.dumps({row.case.id: observations(row) for row in comparisons}, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / "report.md").write_text(report(comparisons, digest), encoding="utf-8")


if __name__ == "__main__":
    main()
