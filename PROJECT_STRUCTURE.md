# Repository structure

This scaffold follows the module map in `Dispute-Architecture.html`. It defines folder boundaries only; runtime services, API routes, UI, CI and Terraform resources remain unimplemented.

```text
.
├── README.md
├── PROJECT_STRUCTURE.md
├── Dispute-Architecture.html
├── dataset/                       # synthetic app inputs, expected outcomes, 14 acceptance scenarios, SOPs
├── fixtures/                      # test-runner adapters only; source fixtures stay in dataset/
├── web/src/
│   ├── app/                       # inbox, case, admin routes
│   ├── features/                  # imports, cases, review, policies
│   ├── components/ui/             # shadcn primitives
│   └── lib/                       # api-client.ts, query-client.ts
├── backend/app/
│   ├── main.py                    # FastAPI application assembly only
│   ├── core/                      # settings.py, identity.py, logging_config.py
│   ├── errors/                    # domain.py, handlers.py, codes.py
│   ├── utilities/                 # redaction.py, digests.py, time.py
│   ├── modules/                   # intake, extraction, triage, retrieval, decisions, drafts, cases, workflow, administration
│   └── adapters/                  # firestore.py, gcs.py, vertex.py, tasks.py; add narrow adapters as needed
├── tests/                         # unit, contract, integration, e2e, evaluation
└── infra/terraform/               # Terraform modules and dev/staging/prod environments
```

## Dependency direction

The web app calls FastAPI. Module routers call services; rules remain deterministic and repositories use adapters. Only adapter code should import vendor SDKs. Cloud Tasks calls an authenticated internal route on the same FastAPI service. The static frontend is served from that single Cloud Run image.

## Module boundaries

- `intake`: MIME validation, normalization, sanitization and deterministic deduplication.
- `extraction`: Unstructured OSS document/text extraction outcomes.
- `triage`: combined Gemini Call 1 schema, classification, entities and priority proposal.
- `retrieval`: versioned SOP lookup through local embeddings and ChromaDB.
- `decisions`: evidence rules and deterministic reply eligibility.
- `drafts`: approved templates and constrained optional Gemini Call 2.
- `cases`: assignment, review, decisions and state changes.
- `workflow`: orchestration, checkpoints, Cloud Tasks and safe retries.
- `administration`: roles, SOP publishing and operational controls.

The source fixtures and policy library remain in `dataset/`; the reference proof-of-concept repository is not included. Empty directories are marked as scaffolding, not implemented features.
