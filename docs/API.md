# HTTP contract (proposed)

## M1 intake and read
POST /v1/submissions accepts multipart form: external_registration_id, event_id, ticket_category, receipt (one text PDF; initial limits 5 MB and 5 pages). Header Idempotency-Key uniquely identifies one attempt per workspace. A replay with the same key and fingerprint returns the original result; changed bytes or fields for the same key return 409. The fingerprint covers accepted fields and bytes. A new key can create a replacement attempt linked to the same registration. Do not accept expected_amount or reviewer state from the uploader. A successful new bounded synchronous request returns 201; replay returns 200. GET /v1/submissions/{id} returns the same record shape without reprocessing. Workspace comes from server context, not a body field. In the local/demo build it is a seeded workspace; v1 does not grant entire-case access to anonymous public users.

Representative response:
```json
{
  "id": "sub_demo_001",
  "workflow": "training_registration_v1",
  "config_version": 1,
  "result": "needs_review",
  "review_state": "pending",
  "fields": {"amount_minor": 34900, "currency": "INR", "reference": "DEMO-0001", "paid_on": "2026-12-07"},
  "checks": [{
    "code": "amount_mismatch",
    "expected_minor": 49900,
    "observed_minor": 34900,
    "evidence": {"page": 1, "snippet": "Amount paid: INR 349.00"}
  }]
}
```
Dates are ISO calendar dates. Field values without evidence are null. Currency and reference formats are validated before comparison; hints from the trusted event may guide parsing but must not replace missing receipt evidence. Use one stable response envelope for errors: code, message, request_id, optional field. Use 413 for size limits, 415 for unsupported media, 422 for invalid fields or corrupt PDF, 404 for missing/unauthorized record access, and 409 for key conflicts or stale reviews. A valid but image-only receipt returns needs_review with unreadable_document, not an HTTP error.

## M2 review
GET /v1/submissions?result=&review_state=&cursor= lists permitted records. POST /v1/submissions/{id}/review accepts decision, optional note (required for reject/request replacement), and expected revision for optimistic concurrency. Keep actor, prior state, and timestamp in an append-only record. Reviewers act explicitly even when automated checks pass. Initial reason codes: missing_field, unreadable_document, amount_mismatch, currency_mismatch, date_outside_window, reused_reference, extraction_unavailable. Document breaking changes and keep the prior contract until its consumers migrate.
