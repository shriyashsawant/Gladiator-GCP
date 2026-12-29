# EDM Project - FinOps Cost Analysis

## 1. Executive Summary

The **Email Dispute Management (EDM)** app is a FastAPI + Next.js modular monolith (`infra/Dockerfile`) designed for Cloud Run, Firestore, Cloud Storage, and Vertex AI (`gemini-3.5-flash-lite` and `text-embedding-005`). PII masking, PDF/DOCX parsing, decision rules, and reply drafting (`reply_templates.json`) run locally without LLM calls, so **Vertex AI accounts for ~91–98% of total cloud cost**.

| Scenario | Daily Volume | Monthly Volume | Monthly Cost (USD) | Monthly Cost (INR @ ₹85/\$) | Annual Cost (USD) | Cost / Case |
|---|---:|---:|---:|---:|---:|---:|
| **LOW** | 100 cases/day | 3,000 cases | **\$3.02** | **₹257** | \$36.24 | \$0.00101 |
| **MEDIUM** | 1,000 cases/day | 30,000 cases | **\$29.68** | **₹2,523** | \$356.16 | \$0.00099 |
| **HIGH** | 10,000 cases/day | 300,000 cases | **\$321.28** | **₹27,309** | \$3,855.36 | \$0.00107 |

*Totals reflect net cost after GCP Free Tier; gross pre-free-tier figures are shown per section.*

---

## 2. Current Application Architecture

- **Single Container (`infra/Dockerfile`)**: Next.js 15 static export (`web/out`) served by FastAPI/Uvicorn (`PORT=8080`) with `orders.jsonl` (SQLite) and local fallback embeddings (`all-MiniLM-L6-v2`) baked in.
- **LangGraph Flow (`backend/app/modules/workflow/`)**: `intake` → `extraction` (local) → `triage` (Gemini) → `retrieval` (Embeddings + in-memory Chroma) → `decisions` (rules) → `drafts` (templates) → `review` (`interrupt` for human decision).
- **Checkpointing (`checkpoint.py`)**: Serialized state is stored inside `cases/{id}.checkpoint` only before `analyze`, `retrieve`, and `review`, then cleared on `SUPPRESSED` or final decision.
- **SOP Reindexer (`sop_service.py`)**: Separate FastAPI app for SOP reindexing; **not deployed**.

---

## 3. GCP Services Inventory

| Service | Status | Code / Config Evidence | Role |
|---|---|---|---|
| **Vertex AI (`gemini-3.5-flash-lite`)** | Confirmed in code | `models.py`, `triage/service.py`, `.env` (`global`) | Case classification & entity extraction |
| **Vertex AI (`text-embedding-005`)** | Confirmed in code | `models.py`, `retrieval/service.py`, `.env` (`us-central1`) | Query & SOP index embeddings |
| **Cloud Firestore** | Confirmed in code | `cases/store.py` (`FirestoreDocuments`) | `cases/{id}`, `checkpoint`, `history/*` |
| **Cloud Storage (GCS)** | Confirmed in code | `cases/files.py`, `retrieval/index_file.py`, `.env` | Emails, attachments, `sop-index/index.json` |
| **Cloud Run** | Assumed / Configured | `infra/Dockerfile`, `workflow/service.py` | Hosts FastAPI + static UI |
| **Cloud Build** | Planned / Assumed | `infra/Dockerfile`, `.github/workflows/ci.yml` | Container CI/CD |
| **Secret Manager / Cloud Logging** | Planned / Platform Default | `settings.py`, `logging` | Secrets & stdout/stderr logs |

---

## 4. Pricing Sources and Assumptions

- **Verified**: 2026-12-29 | **Region**: `us-central1` (`global` for Gemini) | **FX**: `1 USD = ₹85.00 INR` (assumed) | **Month**: 30 days.
- **Official URLs**: [Cloud Run](https://cloud.google.com/run/pricing), [Firestore](https://cloud.google.com/firestore/pricing), [Cloud Storage](https://cloud.google.com/storage/pricing), [Vertex AI](https://cloud.google.com/vertex-ai/generative-ai/pricing), [Cloud Logging](https://cloud.google.com/stackdriver/pricing), [Secret Manager](https://cloud.google.com/secret-manager/pricing), [Cloud Build](https://cloud.google.com/build/pricing).

---

## 5. Server and Hosting Cost

- **Assumed Cloud Run Config** (no manifest in repo): Request-based, **1 vCPU, 2 GiB RAM**, `min-instances = 0` (\$0 idle), `max-instances = 10`.
- **Unit Prices (`us-central1`)**: \$0.000024/vCPU-s (180k free), \$0.0000025/GiB-s (360k free), \$0.40/1M requests (2M free).
- **Per Case**: `8` requests, `2.75s` active (`2.75` vCPU-s, `5.50` GiB-s).

| Metric | Formula | LOW (3k/mo) | MEDIUM (30k/mo) | HIGH (300k/mo) |
|---|---|---:|---:|---:|
| Requests / Compute | `cases * (8 req, 2.75 vCPU-s, 5.5 GiB-s)` | 24k / 8.25k / 16.5k | 240k / 82.5k / 165k | 2.4M / 825k / 1.65M |
| Gross Cost | `vCPU-s * $0.000024 + GiB-s * $0.0000025 + req * $0.40/1M` | \$0.25 | \$2.49 | \$24.89 |
| **Net Hosting Cost** | `max(0, usage - free_tier) * rate` | **\$0.00** | **\$0.00** | **\$18.87** |

*(Optional `min-instances = 1` would add \$19.44/mo idle cost.)*

---

## 6. Firestore Database Cost

- **Unit Prices (`us-central1`)**: Reads \$0.03/100k (`50k/day` free), Writes \$0.09/100k (`20k/day` free), Deletes \$0.01/100k (`20k/day` free), Storage \$0.15/GiB-mo (`1 GiB` free).
- **Per Case**: `59` reads (`1` intake + `1` claim + `3` EDM-13/14 decision + `54` UI list/detail/history), `7.5` writes (`1` create + `1` claim + `3` checkpoints + `2` EDM-13/14 update/history + `0.5` escalation buffer), `0` deletes, `13 KB` storage.

| Metric | Formula | LOW (3k/mo) | MEDIUM (30k/mo) | HIGH (300k/mo) |
|---|---|---:|---:|---:|
| Reads / Writes | `cases * 59` / `cases * 7.5` | 177k / 22.5k | 1.77M / 225k | 17.7M / 2.25M |
| Storage | `cases * 13 KB` | 0.037 GiB | 0.372 GiB | 3.719 GiB |
| Gross Cost | `(R*$0.03 + W*$0.09)/100k + GiB*$0.15` | \$0.08 | \$0.79 | \$7.89 |
| **Net Firestore Cost** | `Billable (R, W, GiB) * rate` | **\$0.00** | **\$0.08** | **\$6.74** |

---

## 7. Storage Cost

- **Unit Prices (`us-central1` Standard)**: \$0.022/GB-mo, Class A \$0.005/1k, Class B \$0.0004/1k.
- **Usage**: `30 KB/case` (measured avg `.eml` = 26.8 KB), `1.2` Class A uploads/case, `1.5` Class B reads/case + `43,200/mo` `sop-index/index.json` `get_blob` checks (`CHECK_EVERY=60s`).

| Component | Formula | LOW (3k/mo) | MEDIUM (30k/mo) | HIGH (300k/mo) |
|---|---|---:|---:|---:|
| Storage | `(cases * 30 KB) * $0.022/GB` | \$0.002 (0.09 GB) | \$0.02 (0.90 GB) | \$0.20 (9.00 GB) |
| Class A + B Ops | `(cases*1.2)*$0.005/1k + (cases*1.5+43.2k)*$0.0004/1k` | \$0.04 | \$0.22 | \$2.00 |
| **Total Storage** | `Storage + Ops` | **\$0.04** | **\$0.24** | **\$2.20** |

---

## 8. Retrieval Cost

- **Firestore Reads**: Counted in Section 6 (**\$0.00** here to avoid double-counting).
- **Vector Search**: In-memory `chromadb.EphemeralClient()` (**\$0.00**).
- **Query Embeddings**: Consolidated in Section 9 (**\$0.00** here).

---

## 9. AI and LLM Cost

- **Model Calls**: Only `triage.analyze` calls Gemini (`gemini-3.5-flash-lite`: **\$0.30/1M** input, **\$2.50/1M** output). `retrieval.search` calls `text-embedding-005` (**\$0.10/1M** input tokens). `extract`, `recommend`, and `draft` use **no LLM**.
- **Per Case**: `1,050` Gemini input tokens & `262.5` output tokens (`1.05x` retry factor); `54` embedding tokens + `540k/mo` for 4 SOP reindexes.

| Component | Formula | LOW (3k/mo) | MEDIUM (30k/mo) | HIGH (300k/mo) |
|---|---|---:|---:|---:|
| Gemini Input | `(cases * 1,050) / 1M * $0.30` | \$0.95 | \$9.45 | \$94.50 |
| Gemini Output | `(cases * 262.5) / 1M * $2.50` | \$1.97 | \$19.69 | \$196.88 |
| Embeddings | `(cases * 54 + 540,000) / 1M * $0.10` | \$0.07 | \$0.22 | \$1.67 |
| **Total AI Cost** | `Input + Output + Embeddings` | **\$2.98** | **\$29.36** | **\$293.05** |

---

## 10. Networking and Other Cloud Costs

| Service | Free Tier & Rate | LOW | MEDIUM | HIGH |
|---|---|---:|---:|---:|
| **Cloud Logging** | 50 GiB/mo free, then \$0.50/GiB (~2 KB/case) | \$0.00 | \$0.00 | \$0.00 |
| **Secret Manager** | 6 versions & 10k accesses/mo free | \$0.00 | \$0.00 | \$0.00 |
| **Cloud Build** | 2,500 build-mins/mo free | \$0.00 | \$0.00 | \$0.00 |
| **Internet Egress** | ~\$0.12/GB beyond 1 GB free (`15 KB/case`) | \$0.00 | \$0.00 | \$0.42 |
| **Total Other** | Sum of above | **\$0.00** | **\$0.00** | **\$0.42** |

---

## 11. Low, Medium and High Usage Scenarios

| Category | LOW (100/day) | MEDIUM (1,000/day) | HIGH (10,000/day) |
|---|---:|---:|---:|
| Server & Hosting | \$0.00 | \$0.00 | \$18.87 |
| Firestore Database | \$0.00 | \$0.08 | \$6.74 |
| Cloud Storage | \$0.04 | \$0.24 | \$2.20 |
| Retrieval (Incremental) | \$0.00 | \$0.00 | \$0.00 |
| AI & LLM | \$2.98 | \$29.36 | \$293.05 |
| Networking & Other | \$0.00 | \$0.00 | \$0.42 |
| **Total Monthly (USD / INR)** | **\$3.02** (₹257) | **\$29.68** (₹2,523) | **\$321.28** (₹27,309) |

---

## 12. Total Monthly and Annual Cost

| Scenario | Daily (USD) | Monthly (USD) | Annual (USD) | Annual (INR @ ₹85) |
|---|---:|---:|---:|---:|
| **LOW** | \$0.10 | \$3.02 | \$36.24 | ₹3,080 |
| **MEDIUM** | \$0.99 | \$29.68 | \$356.16 | ₹30,274 |
| **HIGH** | \$10.71 | \$321.28 | \$3,855.36 | ₹327,706 |

---

## 13. Cost Per Case

| Scenario | Monthly Cases | Monthly Cost | Cost / Case (USD) | Cost / Case (INR) |
|---|---:|---:|---:|---:|
| **LOW** | 3,000 | \$3.02 | **\$0.00101** | ₹0.09 |
| **MEDIUM** | 30,000 | \$29.68 | **\$0.00099** | ₹0.08 |
| **HIGH** | 300,000 | \$321.28 | **\$0.00107** | ₹0.09 |

---

## 14. Cost Optimization Recommendations

1. **Test `gemini-2.5-flash-lite`** (\$0.10/1M in, \$0.40/1M out) vs `gemini-3.5-flash-lite` via `tests/evaluation/` to cut AI spend by **~70–80%**.
2. **Paginate `list_cases`** in `cases/service.py` to avoid streaming all Firestore documents on every UI refresh.
3. **Keep Cloud Run `min-instances = 0`** and strip unused `LocalEmbeddings` from `infra/Dockerfile` in prod.
4. **Add GCS Lifecycle Rules** to archive/delete closed `cases/*` files after retention, and increase `CHECK_EVERY` to reduce `get_blob` polling.
5. **Exclude `/api/health`** from Cloud Logging if high-frequency probes are added.

---

## 15. FinOps Monitoring and Budget Alerts

- **Budgets**: Set alerts at **\$10** (LOW), **\$50** (MEDIUM), and **\$400** (HIGH) with 50% / 80% / 100% thresholds.
- **Guardrails**: Cap Cloud Run `max-instances = 10` and Vertex AI RPM/TPM quotas (retries already capped at 3).
- **Labels**: Tag Cloud Run, GCS, and Firestore with `app=edm` and `env=staging|prod`.

---

## 16. Unknowns and Verification Requirements

- **Cloud Run Sizing**: Production vCPU, RAM, and `min-instances` are unconfigured in `infra/` (assumed 1 vCPU, 2 GiB, `min=0`).
- **Firestore PITR / Backups**: Not configured in code — **Pricing verification required** if enabled.
- **Live Token Telemetry & FX**: Production token averages depend on real email/PDF lengths; INR uses assumed `₹85/USD`.
