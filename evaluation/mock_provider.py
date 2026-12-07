"""Deterministic test double for the documented M3.2 alternate payment labels."""

from dataclasses import asdict, dataclass

from docflow.domain.registration import Evidence, EvidenceField
from docflow.infrastructure.extraction.fallback import FIELDS, ReceiptPage
from docflow.infrastructure.extraction.pdf import (
    ALTERNATE_LABEL,
    ALTERNATE_LABELS,
    MAX_EXCERPT_CHARACTERS,
    payment_line,
)


@dataclass
class MockProvider:
    abstain: bool = False
    calls: int = 0

    async def extract(self, pages: tuple[ReceiptPage, ...], schema: dict[str, object]) -> object:
        self.calls += 1
        candidates: dict[EvidenceField, dict[int | str, Evidence]] = {field: {} for field in FIELDS}
        if not self.abstain:
            for page in pages:
                for line in page.text.splitlines():
                    excerpt = line.strip(" \t")
                    label = ALTERNATE_LABEL.match(excerpt)
                    if label is None or len(excerpt) > MAX_EXCERPT_CHARACTERS:
                        continue
                    key = " ".join(label[1].lower().split())
                    amount, currencies, reference = payment_line(
                        ALTERNATE_LABELS[key] + excerpt[label.end() :]
                    )
                    evidence = Evidence(page.number, excerpt)
                    if amount is not None:
                        candidates["amount_minor"].setdefault(amount, evidence)
                    for code in currencies:
                        candidates["currency"].setdefault(code, evidence)
                    if reference is not None:
                        candidates["reference"].setdefault(reference, evidence)

        response: dict[str, object] = dict.fromkeys(FIELDS)
        for field, values in candidates.items():
            if len(values) == 1:
                value, evidence = next(iter(values.items()))
                response[field] = {"value": value, "evidence": asdict(evidence)}
        return response
