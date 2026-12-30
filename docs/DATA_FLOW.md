# Data flow and storage

What is stored where, how to read and write it, how the checkpoint works, how it runs on GCP, and
what each of us takes in and hands on. `PLAN.md` is the plan; `TEAM_GUIDE.md` lists the stories.

Contents: 1 The stores, 2 Firestore, 3 Checkpoint, 4 Cloud Storage, 5 SQLite, 6 ChromaDB,
7 GCP setup, 8 New mail and triggers, 9 Person by person.

## 1. The stores
| Store | Holds | Who writes | Lasts |
|---|---|---|---|
| **Firestore** | Case, checkpoint, history | The app | Yes |
| **Cloud Storage** | Original email and attachments | Intake (Om) | Yes |
| **SQLite** | Orders, payments | Built by the app at start | Rebuilt at every start |
| **ChromaDB** | SOPs, policies, past cases as vectors | Built by the app at start | Rebuilt at every start |

The rule: what the app cannot rebuild from files in the repository goes to Firestore or Cloud Storage.

## 2. Firestore
### `cases/{case_id}`: one document per case
| Field | Example | Written by |
|---|---|---|
| `case_id`, `sender`, `subject`, `created_at` | `DSP-00001` | Intake |
| `status` | `RECEIVED`, then `READY_FOR_REVIEW` | Intake, graph, decision |
| `version` | `1`, raised when a file is added | Intake, `forget` |
| `body` | `...card **** 4821...` (masked) | Graph |
| `extracted_attachments` | name, masked text, notice | Intake, then graph |
| `file_names` | stored name to the customer's file name | Intake |
| `image_refs` | `["cases/DSP-00001/attachments/photo.jpg"]` | Graph |
| `analysis`, `category`, `priority` | `DISPUTE`, `MEDIUM` | Graph |
| `act_by`, `reasons` | deadline, `["double charge"]` | Graph |
| `sops` | SOP, policy, past cases found | Graph |
| `recommendation` | action, reason, source IDs | Graph |
| `draft` | reply text | Graph |
| `assigned_to` | `officer` for a dispute | Graph |
| `checkpoint` | `{"kind": "msgpack", "data": <bytes>}` or `null` | Graph |

### `cases/{case_id}/history/{id}`: one document per decision or AI run
`actor_id`, `action`, `reason`, `at`, `recommended_action`, `recommended_text`, `chosen_action`,
`final_text`. Only added to, never edited.

### Status, progress bar and history

The progress bar is not saved. The screen works it out from `status` each time it loads the case
(`web/src/features/cases/case-labels.ts`).

| On the case | Progress bar |
|---|---|
| `RECEIVED` | "Read and classified" is the current step |
| `RECEIVED` and `processing_failed` | That step in red |
| `NEEDS_INFORMATION`, no `category` | That step in red |
| `NEEDS_INFORMATION` with a `category` | "Review" in red |
| `READY_FOR_REVIEW`, `ESCALATE` | "Review" is the current step |
| `APPROVED`, `REJECTED`, `SUPPRESSED` | All steps done |

It is not live: it changes when the screen reads the case again, for example after an action.

`history` records what people do (approve, edit, reject, hand to the officer, restore) and, once for
each processing run, what the AI did (`action: processed`, `actor_id: system`):

```text
Read as DISPUTE / PAYMENT_ISSUE, HIGH priority, 93% sure.
Suggested: open_trace. Status: READY_FOR_REVIEW.
Rules: SOP-PAY-04 v1.0 (0.82).
Policies: ...   Past cases: ...
```

It holds labels, IDs and scores only, never words from the email. It is saved in the same write
batch as the finished case (`workflow/audit.py`). It does not record arrivals, failures, new files or
index rebuilds; the request logs show those calls.

### Finding a case
`GET /api/cases/search?ending=3fa` returns the cases whose ID ends that way and that the person may
open. Firestore cannot search by the end of an ID, so this reads every case ID once.

### Read and write
```python
from app.modules.cases.store import get_store

case = get_store().get("DSP-00001")                          # dict, or None
get_store().write("DSP-00001", {"assigned_to": "officer"})   # replaces only the fields named
```
Locally (`APP_ENV=local`) this is a dictionary in memory and is lost on restart. With `staging` or
`prod` it is Firestore. It has been run against real Firestore.

A list query and a decision transaction look like this with the Firestore client:
```python
from google.cloud import firestore

db = firestore.Client()
cases = db.collection("cases")

# inbox: one page of one tab, without the checkpoint, nearest deadline first (unread ones first)
waiting = cases.where(filter=firestore.FieldFilter("status", "in", ["RECEIVED", "ESCALATE"]))
page = waiting.order_by("act_by").offset(0).limit(20).select(["case_id", "subject", "act_by"])
total = waiting.count().get()[0][0].value      # for the number on the tab, about one read

@firestore.transactional
def decide(transaction, ref, expected_version):
    case = ref.get(transaction=transaction).to_dict()
    if case["version"] != expected_version or case["status"] in ("APPROVED", "REJECTED"):
        raise ValueError("the case has moved on")       # use AppError with 409
    transaction.update(ref, {"status": "APPROVED", "version": expected_version + 1,
                             "checkpoint": None})
    transaction.set(ref.collection("history").document(), {"actor_id": "officer"})

decide(db.transaction(), cases.document("DSP-00001"), expected_version=1)
```

## 3. Checkpoint
A checkpoint is LangGraph's bookmark: the graph's state so far, plus the step that runs next. It is
kept in the case document's `checkpoint` field, so it and the readable fields are one write.
Code: `workflow/checkpoint.py`, `workflow/graph.py`, `workflow/service.py`.

### The graph
```text
extract -> analyze -> retrieve -> recommend -> draft -> review (pause) -> END
   |          |                       |
   |          +-> suppress -> END     +-> review   (needs information, or escalate)
   +-> hold -> review                               (nothing readable)
```

### When it is saved
| Save | Next step is | State inside the checkpoint |
|---|---|---|
| 1 | `analyze` | case_id, extraction |
| 2 | `retrieve` | + analysis |
| 3 | `review` | + sops, recommendation, draft |

Other steps do not save. Noise is saved after reading, then once at the end with `checkpoint: null`
and status `SUPPRESSED`. Unreadable mail goes to `review` with one save.

LangGraph calls the saver after every step. `put` looks at which step is next and writes only if it
is in `SAVE_BEFORE`. `get_tuple` turns the stored bytes back into the state.

### Run and resume
```text
process(case_id)
  lock and read the case document       locked -> 409, no document -> 404
  paused at review?                     yes -> refuse (409)
  checkpoint with a step left to run?   yes -> continue from it
  else status is RECEIVED?              yes -> start from the beginning
  else                                  refuse (409): already processed

decide(case_id, review, actor)
  status not decided and paused at review? -> Command(resume=...) -> review step -> save_decision
  else                                        refuse (409)
```
```python
graph.invoke({"case_id": case_id}, thread, durability="sync")   # start
graph.invoke(None, thread, durability="sync")                   # continue after a failure
graph.invoke(Command(resume=decision), thread)                  # continue after the person
```
The lock is `locked_until` on the case (5 minutes). The last save clears it; a failed run clears it
on the way out. So a run costs 1 read and 4 writes.

**Who gets a case:** a dispute, clear or not, or a rule that needs the officer, is assigned to the
officer when it is processed. The rest stay with the agent. Whoever holds a case decides it.

**Passing it on:** `escalate` (agent to officer) and `send_back` (officer to agent) record the reason
in history and pause again for the other person. An agent cannot close a case nobody could read,
unless the officer sent it back.

`thread` is `{"configurable": {"thread_id": case_id}}`. `durability="sync"` saves before the next step
starts.

To look at a checkpoint: `build_graph(get_checkpointer()).get_state(thread)` gives `.values` (the
state) and `.next` (the step to run).

### Failures
`analyze`, `draft`, `review` and the saves are tried 3 times (waits of about 1s and 2s). Our own
errors (`AppError`) are not retried. Then the request fails and someone runs the case again.

| Failed at | Resumes from | Repeated |
|---|---|---|
| Reading the email | The start | Nothing paid for |
| Classification | Save 1 | The classification |
| Search, rules, draft | Save 2 | Not the classification |
| Save 3 | Save 2 | A Gemini draft, if there was one |
| Saving the decision | The pause | Nothing; send the decision again |

A new file: call `forget(case_id)`. It clears the checkpoint, sets `RECEIVED` and raises `version`.

## 4. Cloud Storage
Holds files. Firestore keeps only their names. The helper is `cases/files.py`:
```text
gs://<bucket>/cases/DSP-00001/email/original.eml        uploaded mail
gs://<bucket>/cases/DSP-00001/email/message.txt         a form submission
gs://<bucket>/cases/DSP-00001/attachments/photo.jpg     attachment
gs://<bucket>/sops/SOP-PAY-04.md                        published SOPs
```
```python
from app.modules.cases import files

files.save("DSP-00001", "original.eml", data)    # returns cases/DSP-00001/email/original.eml
files.read("DSP-00001", "original.eml")          # bytes
```
With `BUCKET` empty, files go to the local folder `FILES_DIR` (`/tmp/edm-files`). Unsafe names and
types are refused. The bucket is private; a browser downloads through
`GET /api/cases/{id}/files/{name}`, which checks the role and, for a dispute, the assigned officer.

## 5. SQLite
A single file, `backend/db/edm.db` (`/tmp/edm.db` in the container), built from `dataset/records/orders.jsonl` when the app starts
(`make db` builds it by hand). Never committed, never backed up. Code: `records/repository.py`.

| Table | Columns |
|---|---|
| `orders` (488) | order_id, customer_id, status, currency, delivery (JSON) |
| `payments` (75) | payment_ref, order_id, customer_id, status, amount_minor_units, currency |

```python
from app.core.settings import get_settings
from app.modules.records.repository import find_order

order = find_order(get_settings().sqlite_path, "ORD-900001")   # None if unknown
order["status"], order["payments"][0]["amount_minor_units"]    # 'placed', 489900 (paise)
```
To browse it: `sqlite3 backend/db/edm.db "select * from payments limit 5"`.

ChromaDB keeps its search collections in `backend/db/chroma/` (`/tmp/chroma` in the container).
The folder is ignored by Git: both databases are rebuilt from other data.

**On GCP:** nothing to create. Cloud SQL is not used. Each Cloud Run instance builds its own copy.

## 6. ChromaDB
Runs inside the app; no server. It finds text by meaning. The SOP index is built by `retrieval.store.reindex()` and read by `retrieval.service.search()`.

| Collection | Built from | id | metadata |
|---|---|---|---|
| `sops` | `dataset/rag/sops` (PDF) | `sops:SOP-PAY-04:1` | doc_id, version, section, dispute types |
| `policies` | `dataset/rag/policies` (PDF) | `policies:POL-01:1` | doc_id, version, section, dispute type |
| `history` | `dataset/rag/history/history.jsonl` | `history:HIST-001` | doc_id, dispute type |

```python
from langchain_chroma import Chroma
from app.core.models import embeddings

sops = Chroma(collection_name="sops", embedding_function=embeddings())   # in memory
sops.add_texts(texts, metadatas=metadatas, ids=ids)                      # at start, once
found = sops.similarity_search_with_score("charged twice", k=3)          # smaller score = closer
# For the published SOP index, use index_file.latest() instead: see section 8.
```
`embeddings()` uses Vertex `text-embedding-005` when `GCP_PROJECT_ID` is set and reachable, otherwise
the free local `all-MiniLM-L6-v2`. It chooses once: the two cannot be mixed in one index. The
Dockerfile already downloads the local model.

### Gemini safety checks

- Intake keeps flagged messages in the queue even when they look like automatic replies.
  Extraction checks for instructions aimed at the AI. Triage repeats the check across files
  and when resuming an older extraction. A match pauses the case for a person before Gemini.
- Triage sends masked text as JSON, separate from the system instructions. It hides labelled
  names and addresses on the model copy. The excerpts have a 250,000-byte limit after encoding.
  Use synthetic data only. Pattern matching can miss names, languages and unfamiliar formats.
- `structured(Answer)` in `app.core.gemini` requests JSON with the answer schema, four Gemini
  safety filters and a 4,096-token output limit. Staging and production use Vertex AI only.
  A local synthetic demo can use `GEMINI_API_KEY` without a project or after a connection,
  timeout or quota error. Safety refusals never trigger a second provider.
- Triage checks the returned fields, source quotes, order references and summary before search.
  A blocked or malformed answer goes to human review without a draft or automatic dismissal.
  A temporary outage uses the existing retry and checkpoint flow.
- Local risk checks can raise priority even if Gemini misses a threat. Gemini's safety filters
  and classification prompt handle abusive language. A safety block or an uncertain
  classification keeps the complaint available for human review.

**Paths:** `DATA_DIR` is the dataset folder (`../dataset` locally, `/app/data` in the image). With a
bucket, files are read from `sops/`, `policies/`, `history/history.jsonl` and `rules/sop_rules.json`.

**What the search is based on:** not the email text. The query is the short `summary` Gemini
wrote from the email and attachments, and only documents of the case's `dispute_type` are searched
(general queries search the general ones). SOPs are ranked by their best 3 sections, and each match
is shown as the whole rule. A wrong type or summary therefore gives a wrong search. Nothing is
searched for emails that need no reply, or for a delivery problem where our records do not show the
parcel as delivered.

## 6b. Rules and drafts

Each rule in `rules/sop_rules.json` is applied like this:

| Field | What the code does |
|---|---|
| `needs_one_of` | The customer must have given one of these, or the case is `NEEDS_INFORMATION` |
| `required_evidence` | Shown to the officer as a checklist. Most of it lives in systems we do not have |
| `approver_role` | An officer rule goes to the officer, even for a general query |
| `reply_allowed` | No draft is written when it is false |
| `allowed_actions` | The suggested step is one of these |

An order number that is not in our records also needs information. A SOP or policy is searched only
from its effective date (the index must be rebuilt once after this change).

**Drafts:** the rule's approved template, with no model call. If a detail it needs is missing, the
draft is a neutral line for the person to rewrite. Gemini was tried here and dropped: it added
little to a full template and invented facts to fill a gap.

## 7. GCP setup (console)

| Step | What |
|---|---|
| Enable APIs | Cloud Run, Firestore, Cloud Storage, Vertex AI, Secret Manager, Artifact Registry, Cloud Build |
| Firestore | Create a database in **Native mode**, same region as Cloud Run |
| Bucket | Private, public access prevention on |
| Service account | `roles/datastore.user`, `roles/storage.objectUser` (on the bucket), `roles/aiplatform.user`, `roles/secretmanager.secretAccessor` |
| Secrets | `JWT_SECRET`, `AGENT_PASSWORD`, `OFFICER_PASSWORD`, `ADMIN_PASSWORD` |
| Cloud Run | Image from `infra/Dockerfile`, that service account, **max instances 2**, **request timeout 120s** (the case lock lasts longer), 2 GiB memory to start |
| Environment | `APP_ENV=prod`, `GCP_PROJECT_ID`, `BUCKET`, `EVENTS_AUDIENCE`, `EVENTS_SERVICE_ACCOUNT` |
| Access | Two services from the same image, below: a public gateway and a private backend |
| Firestore indexes | `status` + `act_by` (agent inbox) and `assigned_to` + `status` + `act_by` (officer inbox); turn off indexing for the `checkpoint` field |

Also turn off indexing for `body`: it is long and never searched.

The admin Case history view reads `cases/{id}/history` for the selected case. It shows who did what and why, without the reply text.

The officer's index, once per project:
```bash
gcloud firestore indexes composite create --collection-group=cases \
  --field-config=field-path=assigned_to,order=ascending \
  --field-config=field-path=status,order=ascending \
  --field-config=field-path=act_by,order=ascending
```

### Public gateway, private backend

```
Browser ──► gateway (public) ──► backend (private) ──► Firestore, bucket, Vertex AI
```

The gateway (`backend/app/gateway.py`) serves the screen and passes on only the requests listed in
it. Google refuses anyone else who calls the backend, before the code runs. No VPC is needed, and
both services cost nothing while idle.

| | Backend | Gateway |
|---|---|---|
| Image | `infra/Dockerfile` | the same image |
| Start command | the image's own | `uvicorn app.gateway:app --host 0.0.0.0 --port 8080 --no-access-log` |
| Who may call it | only the gateway's service account (`roles/run.invoker`) | anyone |
| Service account | the roles in the table above | its own, with no other role |
| Environment | the list above and `BEHIND_GATEWAY=true` | `BACKEND_URL` (the backend's address) |
| Size | 2 GiB, max 2, timeout 120s | 512 MiB, max 2, timeout 140s |

Set `BEHIND_GATEWAY=true` only while the backend is private: it makes the login limit trust the
visitor's address that the gateway sends. When a new address is added to the backend, add it to the
gateway's list too; `tests/unit/test_gateway.py` fails until you do.

### Request logs

Each API request prints one JSON line in the gateway and one in the backend
(`core/request_log.py`), which Cloud Run sends to Cloud Logging:

```json
{"severity": "INFO", "message": "POST /api/cases/DSP-1/reviews 200", "request_id": "9f1c...",
 "user": "agent", "role": "customer_support_agent", "case_id": "DSP-1", "status": 200, "ms": 180}
```

Passwords, tokens, email text, files and replies are never logged. The error a person sees carries
the same `request_id`, so in Logs Explorer `jsonPayload.request_id="..."` finds their request, and
`jsonPayload.user="officer"` lists what that account did. Sign-in is one shared account per role,
so this names the role's account, not a person.

No key files: on Cloud Run the clients sign in as the service account. On a laptop, to use real GCP:
`gcloud auth application-default login`.

Cloud Run's disk is memory: it is emptied on restart and counts against the memory limit. For the
demo day, set minimum instances to 1 so the first request is not slow.

## 8. Triggers
**New mail: no trigger.** Every email arrives through our API, so it stores the file and calls
`process(case_id)` itself.

**SOP files: Eventarc and a separate SOP service.** Same image as the API, second Cloud Run service.
```text
upload to sops/ -> Eventarc -> SOP service: retrieval.reindex() -> index_file.publish()
                                       writes gs://<bucket>/sop-index/index.json
API: index_file.latest() -> a new version? rebuild its Chroma collections
```
- Built: `app/sop_service.py`, the event route, and `retrieval/index_file.py` (publish and latest).
  Vanik writes `reindex()` (read `sops/`, split, publish) and the loading in `search()`:
```python
found = index_file.latest()                       # (version, index) or None
collection = chromadb.PersistentClient(path=chroma_path).create_collection(name, metadata={"hnsw:space": "cosine"})
i = found[1]
collection.add(ids=i["ids"], documents=i["texts"], metadatas=i["metadatas"], embeddings=i["vectors"])
```
  Use a new `name` for each version. Before anything is published, call `reindex()` once.
- Deploy the SOP service: same image, command `uvicorn app.sop_service:app --host 0.0.0.0 --port 8080`,
  max instances 1, its own service account (`roles/storage.objectUser` on the bucket,
  `roles/aiplatform.user`), and the same `GCP_PROJECT_ID`, `BUCKET` and `JWT_SECRET` settings, plus
  `EVENTS_AUDIENCE` (its URL) and `EVENTS_SERVICE_ACCOUNT`.
- Allow public requests on it: the app checks Google's signature itself. (With Cloud Run's own
  sign-in check on, the token reaching the app has its signature removed and the check fails.)
- Console: enable Eventarc and Pub/Sub; create a trigger on the bucket for "object finalized" to the
  SOP service, path `/api/events/sops`; give the trigger's account `roles/eventarc.eventReceiver`, and
  the Cloud Storage service agent `roles/pubsub.publisher`. Events can arrive twice; publishing twice
  is harmless. **Not yet deployed or tested**; check the token audience on the first real event.

## 9. Person by person
The chain: Om (files) -> Pankaj (text, facts) -> Vanik (rules) -> Shriyash (action) -> Faizan (reply,
screens) -> a person decides -> Abhishek (history).

**Inside the graph you do not save anything.** Return your result; the checkpoint saver writes it.

Agree these before day 1, because two people depend on each:
- File names: as in section 4. Om writes the storage helper and Pankaj uses it.
- The order number is the `analysis.entities` item with `name == "order_id"`.

## Om: getting emails in
| | |
|---|---|
| **Incoming** | Form (`NewCase`: sender, subject, body) or a `.eml` file, plus attachments |
| **Read** | The request. `get_store().get(id)` to spot a repeat or a decided case |
| **Write** | Original files to Cloud Storage. A new case document: `case_id`, `status="RECEIVED"`, `version=1`, `sender`, `subject`, `created_at`, and each attachment's masked text |
| **Outgoing** | The `case_id` and `files` (the storage paths). A person then presses **Process case**, which calls `/process`. A new file resets the case |
| **Store** | Cloud Storage and Firestore. Never put unmasked text in Firestore |

## Pankaj: reading and understanding
| | |
|---|---|
| **Incoming** | `case_id` |
| **Read** | Every path in the case's `files`: `message.txt` or `original.eml`, then attachments. Return image paths in `image_refs` |
| **Write** | Nothing yourself. Return the objects below |
| **Outgoing** | `extract(case_id) -> Extraction`, then `analyze(extraction) -> Analysis` |
| **Store** | Saved for you: masked `body`, `image_refs`, `analysis`, `category`, `priority`, `act_by`, `reasons` |

```python
Extraction(elements=[TextElement(source_id="m1", page=None, text="...")],
           needs_human=False, image_refs=["cases/DSP-00001/attachments/photo.jpg"])
```
Read your input as `" ".join(e.text for e in extraction.elements)`. Mask it in `extract`.

## Vanik: finding the rules
| | |
|---|---|
| **Incoming** | `Analysis` |
| **Read** | ChromaDB. The published index of `dataset/rag/` |
| **Write** | ChromaDB only, when building the index |
| **Outgoing** | `search(analysis) -> SopSearchResult(status, hits, policies, history)` |
| **Store** | Saved for you in the case field `sops` |

`status` is `matched`, `weak` or `no_match`. Each hit has `sop_id`, `version`, `section`, `excerpt`, `score`.

## Shriyash: choosing the action
| | |
|---|---|
| **Incoming** | `Analysis`, `SopSearchResult` |
| **Read** | `dataset/rules/sop_rules.json` (`allowed_actions`, `reply_allowed`, `required_evidence`) and SQLite |
| **Write** | Nothing yourself |
| **Outgoing** | `recommend(analysis, sops) -> Recommendation(status, action_code, reason, source_ids)` |
| **Store** | Saved for you: `recommendation` and `status` |

```python
from app.core.settings import get_settings
from app.modules.records.repository import find_order
order = find_order(get_settings().sqlite_path, "ORD-900001")   # None if unknown
order["payments"][0]["amount_minor_units"]                     # 489900 paise
```

## Faizan: screens and reply
| | |
|---|---|
| **Incoming** | For the reply: `action_code`, `Analysis`, `SopSearchResult`. For screens: the API |
| **Read** | `dataset/rules/reply_templates.json`. Screens: `GET /api/cases`, `GET /api/cases/{id}` (`CaseDetail`), `.../history` |
| **Write** | Screens send `POST /api/login`, `POST /api/cases`, `POST /api/cases/{id}/process`, `POST /api/cases/{id}/reviews` |
| **Outgoing** | `write_draft(action_code, analysis, sops) -> Draft(action_code, draft_text, source_ids, missing_facts)` |
| **Store** | Saved for you in `draft` |

Every call except login needs the header `Authorization: Bearer <token>`. A review sends:
```json
{"decision": "approve", "reason": "checked the ledger", "expected_version": 1,
 "edited_text": null, "chosen_action": null}
```

## Abhishek: decisions and history
| | |
|---|---|
| **Incoming** | `Review`, the reviewer, and from the graph the `Recommendation` and `Draft` |
| **Read** | The case document. For lists, leave out the `checkpoint` field |
| **Write** | `save_decision`, one transaction: check `version`, set `status`, add one history record, set `checkpoint` to None |
| **Outgoing** | `check_review`, `save_decision`, `get_case -> CaseDetail`, the list, history, file and restore routes |
| **Store** | Firestore `cases/{id}` and `cases/{id}/history` |

A history record (`HistoryEvent`): `actor_id`, `action`, `reason`, `at`, `recommended_action`,
`recommended_text`, `chosen_action`, `final_text`. Only add, never edit.
