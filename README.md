# Email Dispute Management (EDM)

A synthetic application fixture and architecture scaffold for the Gladiator GCP email dispute desk.

## Architecture

The source of truth is [Dispute-Architecture.html](Dispute-Architecture.html): Next.js and TypeScript UI, FastAPI modular monolith, deterministic intake and deduplication, Unstructured OSS, Gemini via Vertex AI, ChromaDB with local embeddings, Firestore metadata, Cloud Storage, Cloud Tasks, Firebase Authentication, Cloud Run, GitLab CI/CD and Terraform.

See [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) for the repository layout and module boundaries. The [dataset](dataset/README.md) contains synthetic application inputs, expected pipeline outcomes, acceptance scenarios, linked fake records, role policy metadata and synthetic SOPs. It is not a model-training corpus.

## Reference boundary

The instructor's [EDM proof of concept](https://github.com/Pavan-gs/ai-services-bbsr/tree/main/06_Gladiator/EDM) is reference material only. No project source, assets, code or dependencies were copied. The architecture and technology choices in `Dispute-Architecture.html` govern this repository.

## Status

This repository is an initial structure scaffold. Empty module folders are placeholders; the application, cloud infrastructure and model behavior are not implemented or validated.

## Synthetic-data notice

All messages, customer identifiers, transactions, evidence summaries and SOPs in `dataset/` are fabricated. SOPs are not production policy. No outbound email, refund authorization or model-driven case closure is included.
