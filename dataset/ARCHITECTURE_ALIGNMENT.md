# Dataset mapping to the dispute desk architecture

| Architecture area | Fixture representation |
| --- | --- |
| Next.js dashboard / FastAPI modular monolith | Case, queue, status, assignment and role fields for UI/API workflows |
| Validation and deduplication | Sanitized message IDs, thread references, receipt keys and 24 replay events; replay expects zero calls and receipt reuse |
| Unstructured OSS | Parser/extraction status, source IDs, attachment references and manual-review holds; OCR/vision fallback disabled |
| Gemini Call 1 | Expected combined category, dispute subtype, entities, priority, missing facts, ambiguity and other claims |
| Priority | Predicted/effective priority and deterministic risk reason |
| Evidence validation | Local evidence reference, image-present flag, no image bytes, officer verdict/reason/time fields |
| ChromaDB retrieval | SOP IDs/version/effective date, no-match/weak-match state and hold expectation |
| Reply gate | Suppress, approved template, constrained draft or hold; expected generative calls |
| Human approval | Final approval role, review reason and audit fields |
| Storage/workflow | Firestore/GCS pointer-style records, Cloud Tasks-safe retry metadata, checkpoint and status |
| Access roles | Customer Support Agent, Dispute Resolution Officer, Administrator permissions and denied operations |

`pipeline_inputs.jsonl` is the application input. `expected_outcomes.jsonl` is a test oracle and is not a Vertex AI prompt. `acceptance_scenarios.jsonl` contains the architecture page's 14 synthetic workflow checks. These files are not model-training partitions and provide no accuracy claim.
