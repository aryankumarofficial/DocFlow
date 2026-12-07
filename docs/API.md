# HTTP contract

## M1 intake and read

`POST /v1/submissions` takes multipart `external_registration_id`, `event_id`, `ticket_category`, and one `receipt` PDF. IDs use 1–64 ASCII letters, digits, underscores, or hyphens and start with a letter or digit. The PDF limit is 5 MB (5,000,000 bytes) and five pages. The server selects the demo workspace and the latest fee version for the submitted event and category. Expected amounts, workspace IDs, and reviewer fields are rejected if submitted.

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

Amounts are integers in minor units. Text rules use an `Amount paid:` line with a plain integer or up to two decimal digits, an explicit INR/USD/EUR/GBP code on the amount line or a `Currency:` line, and a `Payment reference:` line with one to 64 letters, digits, underscores, or hyphens starting with a letter or digit. References preserve case and leading zeros. An amount without a currency uses the two-decimal M1 representation and remains ineligible for comparison until matching receipt currency is present. Unsupported, missing, and ambiguous field values are null. Evidence records exact matched excerpts with 1-based page numbers. Currency mismatches produce `currency_mismatch` and prevent numeric comparison across currencies. A valid image-only PDF returns `needs_review` with `unreadable_document`. Payment dates and windows are deferred, so `paid_on` is always null. `review_state` is always `pending` in M1.

Intake and read errors return `code`, `message`, `request_id`, and an optional `field`. Limits return 413, unsupported media returns 415, invalid inputs or PDFs return 422, unknown or out-of-workspace records return 404, and conflicting replays return 409. Automated results describe paperwork checks. Payment settlement has not been verified.

## M2 review
GET /v1/submissions?result=&review_state=&cursor= lists permitted records. POST /v1/submissions/{id}/review accepts decision, optional note (required for reject/request replacement), and expected revision for optimistic concurrency. Keep actor, prior state, and timestamp in an append-only record. Reviewers act explicitly even when automated checks pass. Initial reason codes: missing_field, unreadable_document, amount_mismatch, currency_mismatch, date_outside_window, reused_reference, extraction_unavailable. Document breaking changes and keep the prior contract until its consumers migrate.
