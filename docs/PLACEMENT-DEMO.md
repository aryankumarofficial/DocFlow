# Synthetic V1 placement walkthrough

The public read-only path is `GET /` on the [staging app](RUNBOOK.md#render-and-managed-postgres).
It shows the six recorded examples below. It has no upload, saved-result lookup or reviewer
controls. The examples use Training Demo Standard at INR 499.00. The result label is
**Checks passed**. Every result is a document check and carries the settlement notice.

## Private walkthrough

Use a fresh disposable database each time, with the [local setup](RUNBOOK.md#local-development)
and [direct loopback reviewer desk](RUNBOOK.md#local-reviewer-desk). Keep the loopback listener
private. Use the frozen PDFs from [V1 release](../evaluation/v1_release/README.md). Fallback
stays off.

| Case | Action | Expected result |
|---|---|---|
| Clean pass | Upload `portal-v1-clean.pdf` for `SYNTH-PLACEMENT-CLEAN`. | **Checks passed**, INR 499.00 and `V1-PORT-482` on page 1. |
| Fee mismatch | Upload `advice-v1-short-with-superseded-copy.pdf` for `SYNTH-PLACEMENT-SHORT`. | **Needs review**, `amount_mismatch`. Page 2 shows INR 425.50. |
| Ambiguity | Upload `advice-v1-two-candidates.pdf` for `SYNTH-PLACEMENT-AMBIGUOUS`. | **Needs review**, `ambiguous_payment_context` and three missing fields. No selected fields or evidence. |
| Reference reuse | Upload the clean PDF with a new key and registration `SYNTH-PLACEMENT-REUSE`. Do this after the clean pass. | **Needs review**, `reused_reference`. |
| Retry | Resend the original clean request with the same file, registration fields and key. | First request is HTTP 201. Retry is HTTP 200 with the same body, submission ID and Location. |
| Reviewer replacement history | Open the fee mismatch in `/review`. Save **Request replacement** with the note “Please upload a receipt for the full fee.” Upload `counterfoil-v1-current-with-history.pdf` from that detail, then approve the new attempt. | The new attempt shows **Checks passed** with trace `008591`. It starts Pending and gets its own approval entry. **Original attempt** returns to the preserved mismatch and request. **Replacement for revision 1** returns to the approved attempt. |

Run this block from the repository root instead of submitting the first four uploads in
the browser. Run this in Bash against the disposable loopback server.

```bash
demo_out=$(mktemp -d)
receipts=evaluation/v1_release
submit() {
  curl -sS --fail-with-body -D "$demo_out/$1.headers" -o "$demo_out/$1.json" \
    -w "$1: HTTP %{http_code}\n" \
    -H "Idempotency-Key: $2" \
    -F "external_registration_id=$3" \
    -F "event_id=training-demo" -F "ticket_category=standard" \
    -F "receipt=@$receipts/$4;type=application/pdf" \
    http://127.0.0.1:3000/v1/submissions
}
submit clean placement-clean SYNTH-PLACEMENT-CLEAN portal-v1-clean.pdf
submit short placement-short SYNTH-PLACEMENT-SHORT advice-v1-short-with-superseded-copy.pdf
submit ambiguous placement-ambiguous SYNTH-PLACEMENT-AMBIGUOUS advice-v1-two-candidates.pdf
submit reuse placement-reuse SYNTH-PLACEMENT-REUSE portal-v1-clean.pdf
submit retry placement-clean SYNTH-PLACEMENT-CLEAN portal-v1-clean.pdf
uv run --locked python -c 'import json, sys; assert json.load(open(sys.argv[1])) == json.load(open(sys.argv[2]))' \
  "$demo_out/clean.json" "$demo_out/retry.json"
diff -i <(grep -i '^location:' "$demo_out/clean.headers") \
        <(grep -i '^location:' "$demo_out/retry.headers")
```

Use the reviewer desk to show the replacement links and decision history. For a fresh automated
replay of all six scenarios, set `TEST_DATABASE_URL` as in the runbook and run
`uv run --locked pytest -q tests/integration/test_staging.py`. The test manages its own fresh
databases. Keep recordings and screenshots synthetic.
