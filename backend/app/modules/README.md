# Backend modules

Structure only. Each module owns its API schemas, application service, pure rules and persistence port when implementation begins. Business rules must not import Google or model SDKs directly.

- `intake`: MIME validation, normalization, sanitization and deterministic deduplication.
- `extraction`: Unstructured OSS document/text extraction outcomes.
- `triage`: combined Gemini Call 1 schema, entity extraction, classification and priority proposal.
- `retrieval`: versioned SOP lookup through local embeddings and ChromaDB.
- `decisions`: evidence rules and deterministic reply eligibility.
- `drafts`: approved templates and constrained optional Gemini Call 2.
- `cases`: assignment, local evidence review records, decisions and state changes.
- `workflow`: orchestration, checkpoints, Cloud Tasks and safe retries.
- `administration`: roles, SOP publishing and operational controls.
