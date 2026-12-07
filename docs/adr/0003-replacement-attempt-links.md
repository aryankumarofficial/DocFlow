# ADR 0003 — Link replacement attempts to review revisions

**Status** Accepted for M2.3

An attempt's saved result and review history describe that PDF. A corrected PDF creates a separate reviewable attempt, linked to the decision revision that requested it. Uploading fulfills that revision's request through the link while leaving the original decision available in its history. A reviewer can save a later request revision if another upload is needed.

The database enforces one child per request revision. The original row lock serializes uploads with decisions while the upload verifies that the request revision is current. An accepted replay is resolved first so later decisions do not prevent a client from recovering a lost response.

A replacement inherits the original fee snapshot. This keeps the expected amount and currency stable even if an event's current pricing has changed. Receipt evidence and check outcomes belong to each attempt.
