# Synthetic application fixtures for the dispute desk

## Purpose

These files are application and acceptance-test fixtures for the architecture in `Dispute-Architecture.html`. They are not a model-training dataset. The application calls Gemini via Vertex AI at runtime; fixture outcomes let the team check routing, policy gates, human review, retries, roles and status persistence. There are no train/validation/test partitions and no model accuracy claims.

## Files

- `pipeline_inputs.jsonl`: sanitized ingress request fixtures, without category, route, priority, SOP result or reply decision. Replays are repeated request payloads in test setup, not an oracle field.
- `unstructured_fixture_outputs.jsonl`: deterministic parser adapter outputs for the synthetic test harness; not LLM results.
- `expected_outcomes.jsonl`: separate test oracle keyed by `sample_id`, with expected category, route, priority, SOP match, reply decision and call count. Keep this outside the model request.
- `acceptance_scenarios.jsonl`: 14 readable end-to-end synthetic acceptance cases, including duplicate replay, bounce, image review, no-SOP hold, invalid output and complex draft path.
- `email_dispute_cases.jsonl`: annotated reference records combining input, roles, workflow metadata and expected outcomes for offline inspection only. Do not send a whole record to Vertex AI.
- `expected_outcomes.csv`: flat test-oracle view.
- `synthetic_world_fixtures.jsonl`: fictional local order, payment, delivery and policy references.
- `role_access_policy.json`: agent, officer and administrator boundaries.
- `sops/`: SOP Markdown/PDF files, handbook and retrieval index.
- `dataset_manifest.json`: release and coverage metadata.
- `ARCHITECTURE_ALIGNMENT.md`: stage-by-stage mapping to the architecture.

## Pipeline contract

The fixture represents deterministic import, MIME normalization, deduplication, local extraction via Unstructured OSS, one combined Gemini Call 1, deterministic priority validation, evidence rules and human review, local embedding retrieval in ChromaDB, deterministic reply eligibility, template or optional Gemini Call 2, human approval, then Firestore/GCS status and audit persistence. Cloud Tasks carries job IDs. The fixture has no Pub/Sub, Cloud Workflows, Gmail, ServiceNow or autonomous agent dependency.

Expected categories are `NON_ACTIONABLE`, `GENERAL_QUERY`, and `DISPUTE`. A review/hold is an operational route, not a fourth category. Only disputes have a subtype. No-match SOPs, conflicts, unseen images, high-risk signals and missing evidence hold for review. Image bytes are never included; only a reference, image-present flag and local-review state are stored.

## Expected generative calls

- Exact duplicate replay: 0; reuse the existing receipt and case.
- Verified system bounce: 0 through deterministic precheck.
- Non-actionable customer message: 1 combined classification call, then suppress a reply.
- General query: 1 combined classification call, then a policy-backed template.
- Dispute requiring investigation: 1 combined classification call; deterministic evidence/policy gate and human review.
- Complex supported dispute requiring a draft: 2 calls, with constrained Call 2 after evidence and SOP gates.

All calls are internal. No model sends mail, authorizes a refund or closes a dispute. Agent approval is required for general responses; officer approval is required for dispute responses.

## Roles and metadata

Customer Support Agent imports, searches, triages, restores suppressed items, answers general queries and escalates; cannot approve disputes or change policy. Dispute Resolution Officer investigates assigned disputes, verifies local evidence, overrides with a reason, approves and resolves; cannot administer roles or SOPs. Administrator manages access, publishes versioned SOPs, monitors failures, retries safe stages and inspects audit metadata; has no routine body access and cannot approve customer responses. The role fields are design metadata; enforce authorization in FastAPI and GCP IAM.

The records include schema/release version, scenario family, source message ID and references, sanitization flags, digest, attachment safety flags, extraction/parser status, expected call count, SOP version/effective date, queue and hold reason, role assignment, tenant/resource scope, audit IDs and suppression/restoration metadata.

## Fixture limitations

All content, identities, transactions, linked records and policies are synthetic. Variants exercise app paths and are not independent traffic samples. Call counts are architecture expectations, not measured model behavior. Local fixture links do not prove customer-provided facts. The synthetic SOPs require SME approval before any production use. No GCP resources, permissions or model deployments are provisioned by these data files.
