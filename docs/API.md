# HTTP contract

## M1 intake and read

`POST /v1/submissions` takes multipart `external_registration_id`, `event_id`, `ticket_category`, and one `receipt` PDF. IDs use 1–64 ASCII letters, digits, underscores, or hyphens and start with a letter or digit. The PDF limit is 5 MB (5,000,000 bytes) and five pages. The server selects the demo workspace and the latest fee version for the submitted event and category. Expected amounts, workspace IDs, provider namespaces, and reviewer fields are rejected if submitted.

The required `Idempotency-Key` header accepts 1–128 printable ASCII characters without whitespace. Within the workspace the key identifies one accepted attempt. A new result returns **201**. A replay with identical registration fields and PDF bytes returns **200** with the original saved response and ID. Changing any accepted field or the PDF bytes returns **409**. Multipart boundaries and filenames are outside the fingerprint. The response includes a `Location` header pointing to `GET /v1/submissions/{id}`. A new key can create another attempt for the same registration. GET returns the saved response without reprocessing.

Example response for a mismatch:

```json
{
  "id": "a4fbcbef-1185-4a74-b55a-35a1d2b45d32",
  "registration": {
    "external_registration_id": "SYNTH-001",
    "event_id": "training-demo",
    "ticket_category": "standard"
  },
  "workflow": "training_registration_v1",
  "config_version": 1,
  "expected_minor": 49900,
  "expected_currency": "INR",
  "result": "needs_review",
  "review_state": "pending",
  "fields": {"amount_minor": 34900, "currency": "INR", "reference": "000123", "paid_on": null},
  "evidence": {
    "amount_minor": {"page": 1, "snippet": "Amount paid: INR 349.00"},
    "currency": {"page": 1, "snippet": "Amount paid: INR 349.00"},
    "reference": {"page": 1, "snippet": "Payment reference: 000123"}
  },
  "checks": [{
    "code": "amount_mismatch",
    "field": "amount_minor",
    "expected_minor": 49900,
    "observed_minor": 34900,
    "evidence": {"page": 1, "snippet": "Amount paid: INR 349.00"}
  }]
}
```

Amounts are integers in minor units. Text rules use an `Amount paid:` line with a plain integer or up to two decimal digits, an explicit INR/USD/EUR/GBP code on the amount line or a `Currency:` line, and a `Payment reference:` line with one to 64 letters, digits, underscores, or hyphens starting with a letter or digit. References preserve case and leading zeros. An amount without a currency uses the two-decimal M1 representation and remains ineligible for comparison until matching receipt currency is present. Unsupported, missing, and ambiguous field values are null. Evidence records exact matched excerpts with 1-based page numbers. Currency mismatches produce `currency_mismatch` and prevent numeric comparison across currencies. A valid image-only PDF returns `needs_review` with `unreadable_document`. Payment dates and windows are deferred, so `paid_on` is always null. The M1 intake and saved-read payload keeps its original `review_state: "pending"` snapshot. The reviewer endpoints expose the live state.

Intake and read errors return `code`, `message`, `request_id`, and an optional `field`. Limits return 413, unsupported media returns 415, invalid inputs or PDFs return 422, unknown or out-of-workspace records return 404, and conflicting replays return 409. Automated results describe paperwork checks. Payment settlement has not been verified.

The [current-payment guard](AI-EVALUATION.md#m36-competing-and-superseded-records) can add `ambiguous_payment_context` to either upload path. When this finding is present, the payment fields are null, their evidence is empty, and the upload does not claim a payment reference. An explicitly current or applied record can also supply fields through supported bracketed payment labels. The fee check uses that record even when a superseded copy shows the full amount. The opt-in extraction path can also add `extraction_fallback_failed`. Both findings produce `needs_review` and have no field or evidence of their own. Existing saved results and replays retain their original fields, findings, and evidence.

## M2.1 local review

The review endpoints require the opt-in, direct loopback reviewer context documented in the [runbook](RUNBOOK.md). The server resolves the actor and workspace after authentication. Missing or incorrect credentials return **401** with a Basic challenge. A disabled or non-local reviewer context returns **403**. Unknown and out-of-workspace submission IDs both return **404**.

- `GET /v1/submissions?result=&review_state=&cursor=` returns `items` and a nullable `next_cursor`. Each item has `id`, `created_at`, `external_registration_id`, `event_id`, `result`, `findings_count`, and `review_state`. Filter by `checks_passed` or `needs_review`, and by `pending`, `approved`, `rejected`, or `replacement_requested`. Omit a filter or leave it blank to include all values. Pages contain up to 20 items ordered by descending creation time and then descending ID. Pass the returned cursor with the same filters to continue. New uploads ahead of the cursor do not shift subsequent pages. Review-state filters reflect the state at each request. Invalid filters or cursors return **422**.
- `GET /v1/submissions/{id}/review` returns the saved intake payload as `submission`, plus live `review_state`, `revision`, and `history` in newest-first order. Submissions begin at `pending`, revision `0`, with empty history.
- `POST /v1/submissions/{id}/review` accepts JSON with `decision`, optional `note`, and the integer `expected_revision` from the detail response. The decisions are `approve`, `reject`, and `request_replacement`. Rejecting or requesting replacement requires a nonblank trimmed note. Notes are limited to 2,000 characters. Extra body fields and invalid inputs return **422**. A successful decision returns **200** with the new audit entry, including `revision`, `actor`, `prior_state`, `state`, `decision`, `note`, and `decided_at`. After a stale revision the API returns **409** with code `stale_review`. Fetch current detail before making another decision.

Each explicitly saved decision advances the revision, including a decision after an earlier review. Automated check results and saved evidence stay independent. Approval records paperwork acceptance. Payment settlement has not been verified.

## M2.2 payment-reference reuse

For each new intake with an unambiguous extracted reference, the server checks the exact reference in the current workspace and its configured provider namespace. The training workflow uses the fixed synthetic namespace `training-demo`. Reference comparisons preserve case and leading zeros. Registration identity for this check is the external registration ID within the workspace, regardless of event or ticket category.

Another submission for the owning registration can use the same reference. Identical replays still return the original saved payload and HTTP 200. A new submission using another registration's reference returns HTTP 201 with `result: "needs_review"` and a `reused_reference` check. The check has `field: "reference"`, null expected and observed amounts, and the page and matched text from the current receipt. The response does not include the other registration's details. This is a paperwork flag. Payment settlement has not been verified.

Existing references are seeded into the same namespace. If pre-existing records collide, the earliest saved submission by creation time owns the reference, with ascending submission ID breaking ties. This rule applies to new attempts after migration. Historical responses and decisions remain as saved.

## M2.3 local replacement uploads

`POST /v1/submissions/{id}/replacements` uses the same reviewer access and workspace checks as the decision endpoint. Send multipart `expected_revision` from the original attempt's review detail and one `receipt` PDF, with an `Idempotency-Key` header. The intake PDF limits apply. The server rejects extra fields and copies the registration ID, event, category, and saved fee snapshot from the original attempt.

With a fresh key, the revision must match the original's current `replacement_requested` decision and have no replacement. Stale revisions return **409** with `stale_review`. A current revision with no request returns **409** with `replacement_not_requested`. A second key for a fulfilled request returns **409** with `replacement_already_uploaded`. Unknown or out-of-workspace originals return **404**.

A successful upload returns **201** with the new saved submission payload and a `Location` pointing to its reviewer detail. The attempt starts at `pending`, revision `0`, and the original keeps its result and decision history. The same workspace key and identical original ID, revision, and PDF bytes return **200** with the same saved payload, even after subsequent review decisions. Changing any of those inputs under that key returns **409** with `idempotency_conflict`. The key namespace is shared with ordinary intake. Filenames and multipart boundaries are outside the fingerprint.

Reviewer detail adds a nullable `replaces` link and a `replacements` list ordered by descending request revision. Each link has `original_id`, `request_revision`, and `replacement_id`. The reviewer inbox includes replacements as independently reviewable attempts. Replacement results and links are available through the reviewer endpoints. An ordinary intake result remains accessible through its existing saved-read endpoint.

The same receipt checks apply to the new PDF against the original fee snapshot. Reference ownership remains scoped by workspace and provider namespace. A replacement for the owning registration can use the same reference. A reference owned by a different registration still produces `reused_reference` with evidence from the new PDF.
