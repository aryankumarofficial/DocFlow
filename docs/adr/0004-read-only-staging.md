# ADR 0004 · Separate read-only staging entry point

DocFlow V1 exposes a fixed synthetic walkthrough during staging. The existing upload
flow has no public authentication and the reviewer account is designed for a direct
loopback connection.

Render starts a FastAPI factory with only the walkthrough and health routes. The private
local factory remains the entry point for live walkthroughs. A staging mode setting
guards factory selection. The staging factory refuses reviewer password configuration.
The demo page does not query saved submissions or expose their identifiers. Readiness
checks the dedicated staging database's expected schema and the active demo fee.

This lets the team check Render startup and managed Postgres before publishing without
opening upload or review. The public examples are maintained alongside the private
rehearsal and require review when the tested scenarios change.
