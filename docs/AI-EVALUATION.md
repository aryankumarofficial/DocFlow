# Extraction, RAG, and evaluation

## M1 baseline
Use generated text PDFs with documented layout and ground-truth labels. Track field exact match after deterministic normalization; for amounts use minor units, for dates ISO text, and preserve leading zeros in references. Check expected versus observed result and the reason codes at the workflow level. Null is correct when the field was not present. Keep file/page provenance.

## M3.1 frozen deterministic baseline

From the repository root, run `uv run --locked python -m evaluation.baseline --output-dir /tmp/docflow-m3.1`. The command regenerates the PDFs, checks the frozen manifest digest, and writes `labels.json`, `observations.json`, and `report.md` alongside the PDFs. The [recorded baseline](M3.1-BASELINE.md) preserves the results from the M3.1 run. The evaluation dataset lives in [`evaluation/`](../evaluation/) and is separate from the demo fixtures.

The development split contains portal and raster receipts. The held-out split contains the full two-page billing statement family. Use development layouts when changing extraction behavior and keep the held-out family for comparison. The manifest digest covers split membership, the fee, PDF hashes, labels, evidence and expected checks. Ground truth describes the payment for the document's current context. Missing values and conflicting candidates are null. Raster-only receipts have visible payment details and no text layer, so their text-layer labels are null. `paid_on` remains deferred.

Evidence scoring checks that the emitted excerpt occurs on its stated page and includes a hand-annotated span that supports the predicted value in context. An amount due, order ID, or historical payment can appear verbatim in the PDF and still fail that check. Metrics describe this small synthetic corpus and use the unchanged deterministic extractor and receipt rules. The workflow comparison treats each PDF as an independent submission against a fixed fee.

## M3.2 optional extraction fallback

The application defaults to deterministic extraction (version 1). Passing a fake adapter as `create_app(fallback_provider=...)` opts local code and tests into extraction version 2 for intake and replacement uploads. The adapter receives only a strict JSON schema and up to five one-based text pages, each capped at 4,000 characters on a complete-line boundary. Receipt text is untrusted. The schema requires three nullable entries (`amount_minor`, `currency`, and `reference`). Each candidate carries a typed value and one exact excerpt of up to 160 characters with its page number. Extra keys, including decision fields, make the response malformed.

Before any adapter call, the opt-in path scans all extracted text for explicit historical-payment markers and conflicts across recognized payment lines. It includes the standard labels and the development forms `Paid total`, `Payment currency`, and `Transaction reference`. Either trigger sends the case to review, even when every baseline field is populated. All payment fields are withheld in these cases because the current payment record is ambiguous. Clean complete receipts and image-only receipts skip the adapter.

The adapter can fill a missing field only when its entire excerpt matches a line on the stated page in the text it received and the payment label and exact value support the proposed field. Amounts use integer minor units, supported currency codes normalize to uppercase, and references preserve case and leading zeros. Unsupported candidates remain unknown. Malformed responses, adapter errors, and the one-second deadline produce `extraction_fallback_failed` and a saved review result. Each attempt calls the adapter at most once. Trusted fee checks and reference reuse still determine findings, and the saved result retains the evidence excerpts without storing full adapter input or diagnostics. The context rules support a limited set of labels and explicit markers. They do not establish which payment is current for arbitrary text layouts.

A future hosted adapter requires separate evaluation and versioned adapter and prompt metadata with high-level timings. Keep full prompt text out of logs.

## M3.3 held-out mock comparison

Run `uv run --locked python -m evaluation.compare_fallback --output-dir /tmp/docflow-m3.3` from the repository root. The runner verifies the full frozen M3.1 manifest, evaluates only the eight held-out billing statements, and writes `report.md` and `observations.json`. See the [recorded per-case comparison](M3.3-COMPARISON.md).

The three paths are rules-only, opt-in with an abstaining provider, and opt-in with a deterministic text-only provider. The abstaining path isolates the context guard. The mock proposes candidates from M3.2's existing alternate labels and uses the original page and line as evidence. Frozen labels and evidence anchors are used for integrity verification and scoring. The comparison runs the same extraction and fee checks used by intake on each PDF independently.

## Release evidence
Separate data by layout/source template to avoid overly similar training/development and test examples. Hold out a layout for the AI comparison; include ambiguous values, missing fields, non-INR, and simulated provider failures. Report denominator, field exact match, incorrect non-null extraction rate, and manual-review rate for rules-only versus fallback. Record latency and model calls per submission if measured. An AI improvement must not increase unsupported acceptance; if the baseline wins, retain it as the default. Report synthetic dataset limitations; never imply production accuracy.

## Optional RAG
Retrieve only approved, versioned policy text for a known event and show highlighted citations in the reviewer UI. If nothing supports the explanation, abstain. Policy retrieval never changes a fee or decision. Measure whether retrieved excerpts actually answer the reference questions before adding generative prose.
