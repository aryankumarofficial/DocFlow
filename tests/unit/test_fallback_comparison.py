import json
from pathlib import Path

import pytest

from evaluation.compare_fallback import compare, main
from evaluation.dataset import CASES, SPLITS
from evaluation.scoring import observe
from tests.synthetic import pdf_bytes

ROOT = Path(__file__).resolve().parents[2]


def test_frozen_comparison_matches_baseline_and_preserves_false_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["evaluation.compare_fallback", "--output-dir", str(tmp_path)])
    main()

    observed = json.loads((tmp_path / "observations.json").read_text())
    held_out = [case for case in CASES if case.family in SPLITS["held-out"]]
    assert observed.keys() == {case.id for case in held_out}
    assert len(held_out) == 8
    assert sum(row["mock"]["provider_calls"] for row in observed.values()) == 5
    for case in held_out:
        pdf = case.pdf()
        comparison = compare(case, pdf)
        assert comparison.rules.observation == observe(case, pdf)
        assert comparison.rules.observation == comparison.abstain.observation
        assert comparison.abstain == comparison.mock
        assert not comparison.guard_triggered
        assert not comparison.recovered
    assert {
        case_id
        for case_id, row in observed.items()
        if row["expected_outcome"] == "needs_review" and row["mock"]["outcome"] == "checks_passed"
    } == {"statement-multiple-records", "statement-historical-record"}
    for case_id in ("statement-multiple-records", "statement-historical-record"):
        assert observed[case_id]["mock"]["provider_calls"] == 0
    assert (tmp_path / "report.md").read_bytes() == (ROOT / "docs/M3.3-COMPARISON.md").read_bytes()


def test_comparison_distinguishes_mock_recovery_from_guard_action() -> None:
    case = CASES[0]
    mock_lines = ("Paid total: EUR 45.75", "Transaction reference: 000Ab7")
    recovery = compare(case, pdf_bytes(("Synthetic example",), mock_lines))
    assert not recovery.guard_triggered
    assert recovery.recovered == ("amount_minor", "currency", "reference")
    assert recovery.abstain.provider_calls == recovery.mock.provider_calls == 1
    assert recovery.mock.observation.fields["reference"].observed == "000Ab7"
    assert recovery.mock.observation.findings == ("currency_mismatch/currency",)

    guarded_pdf = pdf_bytes(("Amount paid: INR 499.00", "Payment reference: 000701"), mock_lines)
    guarded = compare(case, guarded_pdf)
    assert guarded.rules.observation.findings == ()
    assert guarded.guard_triggered
    assert guarded.abstain == guarded.mock
    assert guarded.mock.provider_calls == 0
    assert not guarded.recovered
    assert guarded.mock.observation.findings == (
        "missing_field/amount_minor",
        "missing_field/currency",
        "missing_field/reference",
        "ambiguous_payment_context",
    )
