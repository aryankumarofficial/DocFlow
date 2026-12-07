# UI specification

## M1 submit and result
One form: registration ID, event, category, receipt. Provide static synthetic samples, capped uploads, field-specific errors, and a clear processing state. On success show a summary, expected vs observed values, reason codes in plain language, and page/text evidence. Example copy: “Checks passed. Payment settlement has not been verified.” Never render raw extracted text as HTML.

## M2 review desk
Inbox: status filters, newest first with stable pagination, registration ID, event, findings count, and current review state. Include empty/loading/error states. Detail: expected and observed side by side, evidence expandable by field, decisions and history. Require justification for rejection or replacement requests. After a stale update, refresh the state rather than silently overriding another review.

Use keyboard-accessible labels and controls, semantic status text in addition to colors, visible focus, and responsive result rows. Public demo: prefer a seeded read-only experience with no arbitrary upload. If offering public synthetic upload, isolate data per session and throttle it; reviewer actions must not affect other visitors.
