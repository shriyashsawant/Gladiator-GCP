# Backend scaffold

One FastAPI modular monolith deployed as one Cloud Run service. `app/main.py` will assemble the app; module boundaries live under `app/modules/`; external SDKs belong under `app/adapters/`. This scaffold has no runtime implementation yet.

Planned flow: authenticated API request → deterministic validation/deduplication → Unstructured extraction → Gemini Call 1 → deterministic evidence/reply gate → ChromaDB SOP lookup → template or optional Gemini Call 2 → human approval → Firestore/GCS status. Cloud Tasks invokes authenticated internal processing routes.
