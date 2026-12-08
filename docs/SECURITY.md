# Privacy and security checklist

- Use synthetic demo docs only; avoid real bank/customer data, logos, or genuine reference numbers. No uploaded raw PDFs retained by default. Keep only minimized evidence and metadata; demo data should be reset or expire. If originals become necessary, choose authenticated private object storage, bound reads to owner/workspace, and document retention and deletion.
- Treat documents, model output, callbacks, and logs as untrusted. Enforce file type, file size, page count and parsing resource limits; fail closed on ambiguous data. Escape excerpts in templates. Use parameterized queries, CSRF protection where cookies are used, and safe download rules.
- Use authorized actor/workspace scope on queries, references, and actions. Don't expose a shared mutation console. Before public writable use, test authorization and isolation; otherwise use read-only samples.
- Store secrets in environment/secret settings; commit only placeholders. Redact extracts and references from logs, avoid web exposure of diagnostic details, and mask example identifiers in screenshots. Use network deadlines and bounded model spend.
- Never label paperwork acceptance as payment settlement. Do not publish, connect live accounts, or run migrations against production without approval. Before external launch add retention settings, access review, incident contact, backup/restore verification, dependency update process, and an agreed model-data policy.

## M4.1 staging boundary

Render runs the read-only staging factory. Its public path serves fixed synthetic examples.
The staging factory mounts only the walkthrough and generic health routes. Upload, saved-result
lookup, reviewer and replacement routes belong to the private local factory. Keep the reviewer
desk on direct loopback with `--no-proxy-headers` and a disposable database. Keep reviewer
credentials out of Render. Use a dedicated managed staging database and store its TLS DSN in
Render's secret setting. See the [staging runbook](RUNBOOK.md#render-and-managed-postgres).
