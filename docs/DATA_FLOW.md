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
| **SQLite** | Orders, payments, demo users | Built by the app at start | Rebuilt at every start |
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
| `image_refs` | `["cases/DSP-00001/photo.jpg"]` | Graph |
| `analysis`, `category`, `priority` | `DISPUTE`, `MEDIUM` | Graph |
| `act_by`, `reasons` | deadline, `["double charge"]` | Graph |
| `sops` | SOP, policy, past cases found | Graph |
| `recommendation` | action, reason, source IDs | Graph |
| `draft` | reply text | Graph |
| `assigned_to` | `officer` | Abhishek |
| `checkpoint` | `{"kind": "msgpack", "data": <bytes>}` or `null` | Graph |

### `cases/{case_id}/history/{id}`: one document per decision
`actor_id`, `action`, `reason`, `at`, `recommended_action`, `recommended_text`, `chosen_action`,
`final_text`. Only added to, never edited.

### Read and write
```python
from app.modules.cases.store import get_store

case = get_store().get("DSP-00001")                          # dict, or None
get_store().write("DSP-00001", {"assigned_to": "officer"})   # replaces only the fields named
```
Locally (`APP_ENV=local`) this is a dictionary in memory and is lost on restart. With `staging` or
`prod` it is Firestore. **It has not been run against real Firestore yet.**

Lists and the decision transaction are not written yet (Abhishek). Use the Firestore client directly:
```python
from google.cloud import firestore

db = firestore.Client()
cases = db.collection("cases")

# inbox: leave out the checkpoint, nearest deadline first (Firestore will ask for an index)
query = (cases.where(filter=firestore.FieldFilter("status", "==", "READY_FOR_REVIEW"))
              .order_by("act_by").limit(20)
              .select(["case_id", "subject", "priority", "act_by", "reasons", "status"]))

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
  lock the case (one run at a time)
  read the case document                no document -> 404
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
Holds files. Firestore keeps only their names. **Not written yet** (Om), and
`google-cloud-storage` still has to be added to `backend/pyproject.toml`.
```text
gs://<bucket>/cases/DSP-00001/original.eml      uploaded mail
gs://<bucket>/cases/DSP-00001/message.txt       a form submission
gs://<bucket>/cases/DSP-00001/photo.jpg         attachment
```
```python
from google.cloud import storage

bucket = storage.Client().bucket(settings.bucket)     # add `bucket` to core/settings.py
bucket.blob(f"cases/{case_id}/original.eml").upload_from_string(data, content_type="message/rfc822")
data = bucket.blob(f"cases/{case_id}/original.eml").download_as_bytes()
names = [b.name for b in bucket.list_blobs(prefix=f"cases/{case_id}/")]
```
The bucket is private: no public access. The browser gets a file through the API after a role check.
For local work without GCP, save under a local folder behind the same two functions (save, read).

## 5. SQLite
A single file, `/tmp/edm.db`, built from `dataset/synthetic_world_fixtures.jsonl` when the app starts
(`make db` builds it by hand). Never committed, never backed up. Code: `records/repository.py`.

| Table | Columns |
|---|---|
| `orders` (488) | order_id, customer_id, status, currency, delivery (JSON) |
| `payments` (75) | payment_ref, order_id, customer_id, status, amount_minor_units, currency |
| `users` | username, role (added at first login) |

```python
from app.core.settings import get_settings
from app.modules.records.repository import find_order

order = find_order(get_settings().sqlite_path, "ORD-900001")   # None if unknown
order["status"], order["payments"][0]["amount_minor_units"]    # 'placed', 489900 (paise)
```
To browse it: `sqlite3 /tmp/edm.db "select * from payments limit 5"`.

**On GCP:** nothing to create. Cloud SQL is not used. Each Cloud Run instance builds its own copy.

## 6. ChromaDB
Runs inside the app; no server. It finds text by meaning. **Not written yet** (Vanik).

| Collection | Built from | id | metadata |
|---|---|---|---|
| `sops` | `dataset/sops` | `SOP-PAY-04#1` | sop_id, version, section |
| `policies` | `dataset/policies` | `POL-01` | dispute_type, version |
| `history` | `dataset/history.jsonl` | `HIST-001` | dispute_type, decision |

```python
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

class Local(Embeddings):                      # all-MiniLM-L6-v2, runs on the CPU, free
    model = DefaultEmbeddingFunction()
    def embed_documents(self, texts):
        return [vector.tolist() for vector in self.model(texts)]
    def embed_query(self, text):
        return self.embed_documents([text])[0]

sops = Chroma(collection_name="sops", embedding_function=Local())        # in memory
sops.add_texts(texts, metadatas=metadatas, ids=ids)                      # at start, once
found = sops.similarity_search_with_score("charged twice", k=3)          # smaller score = closer
```
**On GCP, two traps:**
- The model (about 80 MB) downloads on first use into the home folder. The container user has no
  home folder, so download it while building the image and set `HOME` to a readable folder.
- The image copies the data to `/app/sops`, `/app/policies` and `/app/history.jsonl`, while locally it
  is under `../dataset/`. Make the paths settings, as `records_path` is.

## 7. GCP setup (console)
| Step | What |
|---|---|
| Enable APIs | Cloud Run, Firestore, Cloud Storage, Vertex AI, Secret Manager, Artifact Registry, Cloud Build |
| Firestore | Create a database in **Native mode**, same region as Cloud Run |
| Bucket | Private, public access prevention on |
| Service account | `roles/datastore.user`, `roles/storage.objectUser` (on the bucket), `roles/aiplatform.user`, `roles/secretmanager.secretAccessor` |
| Secrets | `JWT_SECRET`, `DEMO_PASSWORD` |
| Cloud Run | Image from `infra/Dockerfile`, that service account, **max instances 1**, 2 GiB memory to start |
| Environment | `APP_ENV=prod`, the bucket name, the Vertex region |
| Access | Allow public requests; the app's own login protects it |
| Firestore index | `status` + `act_by`; turn off indexing for the `checkpoint` field |

No key files: on Cloud Run the clients sign in as the service account. On a laptop, to use real GCP:
`gcloud auth application-default login`.

Cloud Run's disk is memory: it is emptied on restart and counts against the memory limit. For the
demo day, set minimum instances to 1 so the first request is not slow.

## 8. New mail and triggers
**Do we need Eventarc on Cloud Storage? No, not for this project.**

Every email arrives through our own API, so the app already knows: it stores the file, then calls
`process(case_id)` in the same request. No mailbox connection is in scope.

A trigger would add:
- Eventarc carries Cloud Storage events over Pub/Sub, which we left out of scope.
- Events can arrive more than once, so duplicates must be handled.
- One event per file: an email with three attachments fires several times.
- Another endpoint to secure, and no user waiting to see an error.

It becomes worth it only if **another system** drops mail straight into the bucket. Then: Eventarc
trigger on "object finalized", filtered in code to `original.eml`, calling a protected endpoint that
creates the case once and runs `process`.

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
| **Write** | Original files to Cloud Storage. A new case document: `case_id`, `status="RECEIVED"`, `version=1`, `sender`, `subject`, `created_at` |
| **Outgoing** | The `case_id`, then `workflow.service.process(case_id)`. After a new file: `workflow.service.forget(case_id)` |
| **Store** | Cloud Storage and Firestore. Never put unmasked text in Firestore |

## Pankaj: reading and understanding
| | |
|---|---|
| **Incoming** | `case_id` |
| **Read** | The files in Cloud Storage under `cases/{id}/` |
| **Write** | Nothing yourself. Return the objects below |
| **Outgoing** | `extract(case_id) -> Extraction`, then `analyze(extraction) -> Analysis` |
| **Store** | Saved for you: masked `body`, `image_refs`, `analysis`, `category`, `priority`, `act_by`, `reasons` |

```python
Extraction(elements=[TextElement(source_id="m1", page=None, text="...")],
           needs_human=False, image_refs=["cases/DSP-00001/photo.jpg"])
```
Read your input as `" ".join(e.text for e in extraction.elements)`. Mask it in `extract`.

## Vanik: finding the rules
| | |
|---|---|
| **Incoming** | `Analysis` |
| **Read** | ChromaDB. At start: `dataset/sops`, `dataset/policies`, `dataset/history.jsonl` |
| **Write** | ChromaDB only, when building the index |
| **Outgoing** | `search(analysis) -> SopSearchResult(status, hits, policies, history)` |
| **Store** | Saved for you in the case field `sops` |

`status` is `matched`, `weak` or `no_match`. Each hit has `sop_id`, `version`, `section`, `excerpt`, `score`.

## Shriyash: choosing the action
| | |
|---|---|
| **Incoming** | `Analysis`, `SopSearchResult` |
| **Read** | `dataset/sops/sop_rules.json` (`allowed_actions`, `reply_allowed`, `required_evidence`) and SQLite |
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
| **Read** | `dataset/sops/reply_templates.json`. Screens: `GET /api/cases`, `GET /api/cases/{id}` (`CaseDetail`), `.../history` |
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
