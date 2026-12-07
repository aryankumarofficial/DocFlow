from pathlib import Path

import pytest

from evaluation import guard_layouts, validate_guard
from evaluation.scoring import contains_excerpt, page_texts

ROOT = Path(__file__).resolve().parents[2]


def test_frozen_layout_report_and_evidence_reproduce(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["evaluation.validate_guard", "--output-dir", str(tmp_path)])
    validate_guard.main()

    assert (tmp_path / "report.md").read_bytes() == (
        ROOT / "docs/M3.5-GUARD-VALIDATION.md"
    ).read_bytes()
    for case in guard_layouts.CASES:
        pages = page_texts((tmp_path / f"{case.id}.pdf").read_bytes())
        for anchors in case.expected.evidence.values():
            for anchor in anchors:
                assert 1 <= anchor.page <= len(pages)
                assert contains_excerpt(pages[anchor.page - 1], anchor.snippet)


def test_changed_manifest_is_rejected_before_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_if_called(pdf: bytes) -> None:
        pytest.fail("Extractor called before verifying the frozen manifest")

    monkeypatch.setattr("sys.argv", ["evaluation.validate_guard", "--output-dir", str(tmp_path)])
    monkeypatch.setattr(guard_layouts, "DATASET_SHA256", "changed")
    monkeypatch.setattr(validate_guard, "extract_current_receipt", fail_if_called)

    with pytest.raises(SystemExit, match="^2$"):
        validate_guard.main()

    assert not list(tmp_path.iterdir())
