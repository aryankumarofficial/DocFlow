# Extraction, RAG, and evaluation

## M1 baseline
Use generated text PDFs with documented layout and ground-truth labels. Track field exact match after deterministic normalization; for amounts use minor units, for dates ISO text, and preserve leading zeros in references. Check expected versus observed result and the reason codes at the workflow level. Null is correct when the field was not present. Keep file/page provenance.

## M3 optional hosted model
Input: the minimum page text needed, page labels, and a rigid field schema. Do not send raw PDFs, real records, credentials, or expected fees to the model. Treat input as untrusted. The model returns candidates and evidence per field, not a decision. Validate schema, normalize deterministically, and verify each excerpt against the named page; discard unsupported values. A deadline, error, missing key, or exhausted budget routes to manual review. Do not retry indefinitely. Record adapter/model and prompt versions and high-level timings without logging raw prompts.

## Release evidence
Separate data by layout/source template to avoid overly similar training/development and test examples. Hold out a layout for the AI comparison; include ambiguous values, missing fields, non-INR, and simulated provider failures. Report denominator, field exact match, incorrect non-null extraction rate, and manual-review rate for rules-only versus fallback. Record latency and model calls per submission if measured. An AI improvement must not increase unsupported acceptance; if the baseline wins, retain it as the default. Report synthetic dataset limitations; never imply production accuracy.

## Optional RAG
Retrieve only approved, versioned policy text for a known event and show highlighted citations in the reviewer UI. If nothing supports the explanation, abstain. Policy retrieval never changes a fee or decision. Measure whether retrieved excerpts actually answer the reference questions before adding generative prose.
