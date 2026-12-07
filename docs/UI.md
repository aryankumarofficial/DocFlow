# UI specification

## M1 submit and result

The local Jinja upload page has labeled registration, event, category, and receipt controls and downloadable synthetic match and mismatch samples. It shows the 5 MB and five-page limits before upload. During a request, the submit button is disabled and a live status message is displayed. Validation errors display inline and focus the relevant control when available.

The upload page URL carries a server-generated attempt key. If the response is lost, Retry uses the same key and form data. Reloading the attempt URL preserves the key. A browser may clear its selected file on reload. The user can reselect the same PDF to recover the saved result. Starting a new upload creates a new key. A successful request navigates to the original saved result, including after replay.

The result shows expected and observed amounts, payment reference, findings in plain language, and escaped page-numbered excerpts. Unknown fields are labeled. Every result states “Payment settlement has not been verified.”

## M2 review desk
Inbox: status filters, newest first with stable pagination, registration ID, event, findings count, and current review state. Include empty/loading/error states. Detail: expected and observed side by side, evidence expandable by field, decisions and history. Require justification for rejection or replacement requests. After a stale update, refresh the state rather than silently overriding another review.

Use keyboard-accessible labels and controls, semantic status text in addition to colors, visible focus, and responsive result rows. Public demo: prefer a seeded read-only experience with no arbitrary upload. If offering public synthetic upload, isolate data per session and throttle it; reviewer actions must not affect other visitors.
