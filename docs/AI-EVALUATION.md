# Extraction, RAG, and evaluation

## M1 baseline
Use generated text PDFs with documented layout and ground-truth labels. Track field exact match after deterministic normalization; for amounts use minor units, for dates ISO text, and preserve leading zeros in references. Check expected versus observed result and the reason codes at the workflow level. Null is correct when the field was not present. Keep file/page provenance.

## M3.1 frozen deterministic baseline

From the repository root, run `uv run --locked python -m evaluation.baseline --output-dir /tmp/docflow-m3.1`. The command regenerates the PDFs, checks the frozen manifest digest, and writes `labels.json`, `observations.json`, and `report.md` alongside the PDFs. The [recorded baseline](M3.1-BASELINE.md) preserves the results from the M3.1 run. The evaluation dataset lives in [`evaluation/`](../evaluation/) and is separate from the demo fixtures.

The development split contains portal and raster receipts. The held-out split contains the full two-page billing statement family. Use development layouts when changing extraction behavior and keep the held-out family for comparison. The manifest digest covers split membership, the fee, PDF hashes, labels, evidence and expected checks. Ground truth describes the payment for the document's current context. Missing values and conflicting candidates are null. Raster-only receipts have visible payment details and no text layer, so their text-layer labels are null. `paid_on` remains deferred.

Evidence scoring checks that the emitted excerpt occurs on its stated page and includes a hand-annotated span that supports the predicted value in context. An amount due, order ID, or historical payment can appear verbatim in the PDF and still fail that check. Metrics describe this small synthetic corpus and use the unchanged deterministic extractor and receipt rules. The workflow comparison treats each PDF as an independent submission against a fixed fee.

## M3.2 optional extraction fallback

M3.2 used deterministic extraction version 1 by default and opt-in version 2. Passing a fake adapter as `create_app(fallback_provider=...)` selects the optional path for intake and replacement uploads. The adapter receives only a strict JSON schema and up to five one-based text pages, each capped at 4,000 characters on a complete-line boundary. Receipt text is untrusted. The schema requires three nullable entries (`amount_minor`, `currency`, and `reference`). Each candidate carries a typed value and one exact excerpt of up to 160 characters with its page number. Extra keys, including decision fields, make the response malformed.

The original M3.2 guard scanned all extracted text for explicit historical-payment markers and conflicts across recognized payment lines. It recognized the standard labels and the development forms `Paid total`, `Payment currency`, and `Transaction reference`. Either trigger sent the case to review and withheld all payment fields, even when the baseline populated every field. Clean complete receipts and image-only receipts skip the adapter.

The adapter can fill a missing field only when its entire excerpt matches a line on the stated page in the text it received and the payment label and exact value support the proposed field. Amounts use integer minor units, supported currency codes normalize to uppercase, and references preserve case and leading zeros. Unsupported candidates remain unknown. Malformed responses, adapter errors, and the one-second deadline produce `extraction_fallback_failed` and a saved review result. Each attempt calls the adapter at most once. Trusted fee checks and reference reuse still determine findings, and the saved result retains the evidence excerpts without storing full adapter input or diagnostics. The context rules support a limited set of labels and explicit markers. They do not establish which payment is current for arbitrary text layouts.

A future hosted adapter requires separate evaluation and versioned adapter and prompt metadata with high-level timings. Keep full prompt text out of logs.

## M3.3 held-out mock comparison

Run `uv run --locked python -m evaluation.compare_fallback --output-dir /tmp/docflow-m3.3` from the repository root. The runner verifies the full frozen M3.1 manifest, evaluates only the eight held-out billing statements, and writes `report.md` and `observations.json`. See the [recorded per-case comparison](M3.3-COMPARISON.md).

The three paths are rules-only, opt-in with an abstaining provider, and opt-in with a deterministic text-only provider. The abstaining path isolates the context guard. The mock proposes candidates from M3.2's existing alternate labels and uses the original page and line as evidence. Frozen labels and evidence anchors are used for integrity verification and scoring. The runner applies the original M3.3 extraction paths and the application fee checks to each PDF independently.

## M3.4 current-payment record selection

Both uploads select one current payment before running fee and reference reuse checks. The deterministic path is version 3 and the opt-in path is version 4. Fresh synthetic development receipts in [tests/current_payment_fixtures.py](../tests/current_payment_fixtures.py) exercise competing payments, split records, historical context, and clean receipts.

The rules treat adjacent recognized payment lines as a record. A visible separator or record heading starts another block. An uninterrupted record can continue across pages. Current and historical headings label sections. If historical context is present, a single explicit current block can supply evidence. Pipe-delimited lines with recognized payment fields or monetary cells are possible competing records and require review when they could be current. Alternate fallback labels participate in detecting conflicts. Only the standard labels supply deterministic values.

When selection is ambiguous, DocFlow saves `ambiguous_payment_context`, withholds the payment fields and their excerpts, and skips reference claiming and optional recovery. A uniquely identified record can still have missing fields. Optional recovery can use supported evidence from the selected record, with historical text excluded and original pages and excerpt locations preserved.

After development, rerun the held-out comparison with `uv run --locked python -m evaluation.compare_fallback --current-payment --output-dir /tmp/docflow-m3.4`. The runner checks the original digest and generates the [M3.4 comparison](M3.4-COMPARISON.md) and per-case JSON. Running without the flag reproduces the M3.3 snapshot.

## M3.5 deterministic guard validation

Run `uv run --locked python -m evaluation.validate_guard --output-dir /tmp/docflow-m3.5` from the repository root. The runner verifies the frozen M3.5 and original M3.1 manifest digests before scoring. It writes the eight new PDFs, `labels.json`, `observations.json`, and a [per-layout report](M3.5-GUARD-VALIDATION.md). The cashier counterfoil and remittance advice cases cover clear current payments, history, unresolved or split items, and a non-INR payment. The eight original billing statements run as a separate regression cohort. Each PDF uses the archived version 3 selector and the same independent fee check.

## M3.6 competing and superseded records

The default extractor is version 5 and the opt-in extractor is version 6. The same selector runs on initial and replacement uploads. Explicit item, entry, and record headings can identify competing entries even when a competitor has missing values. Bracketed payment cues can also establish a potential record. A superseded copy is historical. An explicitly current or applied record can supply bracketed amounts and trace references when the whole line matches the supported label and value grammar. These excerpts retain the original page and line and use the same value and length rules as standard fields.

When competing records or conflicting values prevent selection of one current record, the upload goes to review with no field evidence or reference claim. A selected current record can supply a supported short amount, which the existing fee check compares against the trusted fee. Optional recovery remains disabled by default. When enabled, it retains its existing evidence rules and can use only eligible text from the selected current record.

Run `uv run --locked python -m evaluation.validate_guard --m3.6 --output-dir /tmp/docflow-m3.6` to score version 5 on both frozen cohorts against their original manifests. The M3.4 and M3.5 commands still reproduce the version 3 reports.

## Release evidence
Separate data by layout/source template to avoid overly similar training/development and test examples. Hold out a layout for the AI comparison; include ambiguous values, missing fields, non-INR, and simulated provider failures. Report denominator, field exact match, incorrect non-null extraction rate, and manual-review rate for rules-only versus fallback. Record latency and model calls per submission if measured. An AI improvement must not increase unsupported acceptance; if the baseline wins, retain it as the default. Report synthetic dataset limitations; never imply production accuracy.

## Optional RAG
Retrieve only approved, versioned policy text for a known event and show highlighted citations in the reviewer UI. If nothing supports the explanation, abstain. Policy retrieval never changes a fee or decision. Measure whether retrieved excerpts actually answer the reference questions before adding generative prose.
