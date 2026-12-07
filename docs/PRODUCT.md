# Product brief

## Who and why
Primary user: a training/event organizer reviewing paid registrations. Job: find paperwork exceptions quickly without pretending that an uploaded receipt proves settlement. A review should show expected vs observed values and their source, not only a score or generated explanation.

## v1: one workflow, many events
Use a standalone app with one versioned workflow preset, training_registration_v1. Multiple seeded events and categories can have different immutable versions of fees, currency, and payment windows. Use a server-supplied fee table; never use a receipt or uploaded form to determine how much was owed. Required inputs: registration ID, event ID, ticket category, and text PDF receipt. Core outputs: extracted fields, check findings, optional reviewer decision, decision audit trail. The public portfolio demo is synthetic-only.

UI includes submission/demo, review inbox, and evidence/decision detail. Core results: checks_passed or needs_review. A reviewer may approve, reject, or request replacement. A local replacement upload creates a linked pending attempt using the original fee snapshot. An approval only accepts paperwork. The local reviewer desk includes a workspace-scoped inbox, decision history, and a cross-registration payment-reference flag that shows the current receipt’s evidence. See the [roadmap](ROADMAP.md) for remaining work.

## Out of scope for v1
Scanned images/OCR, arbitrary document families, rules UI, spreadsheet import, email automation, payment-provider reconciliation, production tenancy, webhook integrations, and agency branding. RAG isn't required for the core v1 and may be added only after deterministic behavior and extraction evaluation are solid.

## What grows later
V1.1: pilot exactly one external site using server-to-server auth, scoped credentials, a safe retry contract, and signed result callbacks. V2 candidate: pilot a distinct workflow (e.g. scholarship document intake); look for repeatable input mapping, rules, and evidence behavior before making templates or onboarding agencies. Meaningful usage determines whether to add permissions, workspaces, durable jobs, and lifecycle controls.

## Acceptance
Show a clean receipt, wrong amount, reused reference on a different registration, and missing field. Demonstrate safe retry without duplicate processing. Show human action and history. Use held-out fixtures and report an honest baseline comparison if an LLM is enabled.
