# UI specification

## M1 submit and result

The local Jinja upload page has labeled registration, event, category, and receipt controls and downloadable synthetic match and mismatch samples. It shows the 5 MB and five-page limits before upload. During a request, the submit button is disabled and a live status message is displayed. Validation errors display inline and focus the relevant control when available.

The upload page URL carries a server-generated attempt key. If the response is lost, Retry uses the same key and form data. Reloading the attempt URL preserves the key. A browser may clear its selected file on reload. The user can reselect the same PDF to recover the saved result. Starting a new upload creates a new key. A successful request navigates to the original saved result, including after replay.

The result shows expected and observed amounts, payment reference, findings in plain language, and escaped page-numbered excerpts. Unknown fields are labeled. Every result states “Payment settlement has not been verified.”

## M2.1 local review desk

With local review enabled, the receipt result links to the reviewer inbox at `/review`. The inbox shows registration ID, event, automated result, findings count, and current review state. Filters apply to the automated result and human review state. The next-page link retains the filters and continues in newest-first order. The inbox shows loading, empty, and invalid-filter messages.

`/review/{id}` shows the saved expected and observed amounts side by side, expandable page-numbered excerpts, findings, current human review state, and decision history. Choose Approve, Reject, or Request replacement. The last two require a note. A stale decision reloads the detail with the latest state and history for the reviewer to read before choosing again. The same paperwork-only settlement notice appears on the receipt and review screens.

A reused payment reference appears as a finding on the flagged receipt and in its reviewer detail. The expandable reference excerpt shows the current receipt’s page and text.

Reviewer controls are limited to direct local synthetic use. Public release and replacement uploads are later work.
