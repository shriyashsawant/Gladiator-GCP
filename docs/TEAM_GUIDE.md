# Team guide

Who builds what. `PLAN.md` is the plan; this explains your part of it. What data you read and write
is in `DATA_FLOW.md`.
Board: https://github.com/users/shriyashsawant/projects/1

## How an email moves
```text
Om: submit  ->  Pankaj: read and classify  ->  Vanik: find the rules  ->  Shriyash: choose the action
            ->  Faizan: draft the reply    ->  a person reviews       ->  Abhishek: saves it all
```
A module is one folder in `backend/app/modules/`. `router.py` is the URL, `schemas.py` the shape of
the data, `service.py` the logic. You mostly write the `service.py` of your folder. A function that
says `not_built("EDM-..")` is waiting for you.

## What gets saved, and where
**Everything the app saves goes to Firestore.** Uploaded files go to Cloud Storage. SQLite (orders,
payments, demo users) and ChromaDB (SOPs, policies, past cases) are only read by the case flow.

| | What it is | Where | Kept? |
|---|---|---|---|
| State | Working notes of one graph run (`CaseState`) | Memory | No, gone when the request ends |
| Case record | How the email stands now | Firestore `cases/{id}` | Yes, updated |
| History | What was recommended and what the person chose | Firestore `cases/{id}/history` | Yes, only added to |

**One case is one document.** Our saver (`workflow/checkpoint.py`) writes the readable fields and
LangGraph's checkpoint together, three times: after reading the email, after Gemini's analysis, and at
the review pause. Graph steps do not save anything themselves. The person's decision is one
transaction that updates the case, adds a history record and clears the checkpoint.

**Orders and payments** are loaded into SQLite when the app starts (`make db` builds it by hand).
Use `records.repository.find_order(path, order_id)`. The file is `/tmp/edm.db` and is never committed.

**Human review:** the graph pauses (`interrupt`). The review request checks the person's rights and
resumes it (`Command(resume=...)`). Noise is not paused.

**If a run fails:** Gemini steps and saves are tried 3 times. If it still fails, press Retry (run the
case again): LangGraph continues from the checkpoint.
`recommend` decides what to do (rules); `draft` writes what to say.

The case store and these saves are in the base, tested in memory only. The decision, history and
lists are still to be built.

## Start (everyone, once)
```bash
git clone -b dev https://github.com/shriyashsawant/Gladiator-GCP.git
cd Gladiator-GCP
make setup PY=python3.13      # or python3.12, and Node 22
cp .env.example .env          # fill in JWT_SECRET and the three passwords
make run                      # http://127.0.0.1:8000/docs
make check
```

## Every story
1. Move your card to **In progress**.
2. `git switch dev && git pull && git switch -c feat/EDM-05-triage`
3. Build it, add a test, run `make check`.
4. Open a pull request into `dev`, move the card to **In review**, ask one person to review.
5. After the merge, move it to **Done**.

Do not wait for each other: the `schemas.py` files fix the data shapes, so fake the step before yours.
Changing a `schemas.py` needs agreement from the people who use it.

## Om (@ompatil034): Getting emails in, and proving it works
An email typed in a form or uploaded as `.eml`, with its files, becomes one case. At the end you run the 14 scenarios and report what passed.

- **You need:** Nothing to start: the case store is in the base (`cases/store.py`).
- **Others need from you:** A case with a stable ID and files in Cloud Storage, for everyone.

### Story 01, day 1: Submit an email (#2)
- **Work in:** `backend/app/modules/intake/router.py (create_case); add service.py`
- **Do:** Check the fields. A repeat of the same email returns the same case. A bounce is suppressed. Save through the case service.

The form saves the original body privately as `message.txt`. Both submission paths mask text
and use the reviewed sender and subject rules to suppress bounces and automatic replies.
An officer's new case is assigned to that officer.

### Story 02, day 1: Upload files and .eml (#3)
- **Work in:** `backend/app/modules/intake/router.py (upload_document, upload_email)`
- **Do:** Check type and size. Store the original in Cloud Storage. Images are stored, never read.

Set `BUCKET` (legacy alias `STORAGE_BUCKET`) to a private Cloud Storage bucket with uniform bucket-level access and
public access prevention explicitly enforced. Limit access to authorized identities. The service
account needs bucket metadata read and object create, read and delete permissions. Intake checks
both bucket settings before storing a batch and uses generation checks for retries and cleanup.
Local runs use `FILES_DIR` when the bucket is empty. Failed cleanup can leave private files behind.

Intake accepts PDF, text-only DOCX, and single-frame JPEG, PNG and WebP as supporting
files. It limits an upload to 10 MiB and an email to five attachments, with a 10 MiB decoded
content budget including expanded DOCX files. PDFs are limited to 20 pages. Image checks verify
file integrity and dimensions. Only humans use the stored images as evidence.

The case document keeps the private object references in `original_eml_ref`, `document_refs` and
`uploaded_image_refs`. Attached images also appear in the existing `image_refs` field. The exact
email and its headers remain in the private original. Case metadata stores hashes of message
identifiers for matching. References use `cases/{id}/{name}` for the case file API.
Officers can upload to their assigned cases. Agents can upload to unassigned cases and their
own assigned cases. Validate inline MIME images like attachments. Reject HTML data URLs before
saving the original. Keep private originals out of submission responses.

Only the caller that creates a new case starts the graph. Processing and file updates use the
five-minute case lock in Firestore. Overlapping requests can return a retryable HTTP 409.
HTTP 201 confirms the case is saved. If processing is incomplete, the response includes
`RECEIVED`, the case ID and retry instructions. An authorized caller can use
`POST /api/cases/{case_id}/process` to continue from the last checkpoint. Replaying a
submission returns the current case without running the graph again.

### Story 15, day 5: Run the scenarios (#16)
- **Work in:** `tests/, dataset/acceptance_scenarios.jsonl`
- **Do:** Run all 14, record what really happened, list what failed.

## Pankaj (@Pankaj2612): Reading and understanding the email
Turn the email and documents into clean, masked text, then ask Gemini once what it is about and check the answer.

- **You need:** Om's saved files. Access to Vertex AI from Shriyash.
- **Others need from you:** `Extraction` and `Analysis`, which Vanik, Shriyash and Faizan use.

### Story 04, day 2: Read text out of the email (#5)
- **Work in:** `backend/app/modules/extraction/service.py (extract)`
- **Do:** Unstructured partition_email, partition_text, partition_docx. Mask card and account numbers. If nothing is readable, set needs_human.

### Story 05, day 2: Classify (#6)
- **Work in:** `backend/app/modules/triage/service.py (analyze)`
- **Do:** One Gemini call through LangChain with structured output. Category, dispute type, priority, details with the quote they came from.

### Story 06, day 2: Missing details and priority (#7)
- **Work in:** `backend/app/modules/triage (add rules.py)`
- **Do:** Check the model's answer in code. List what is missing. Set priority, act_by and the reasons using the table in PLAN.md.

## Vanik (@vanik5937): Finding the right rule
Load the SOPs, customer policies and past cases into ChromaDB and return the ones that fit a case.

- **You need:** Pankaj's `Analysis` (fake it until day 2).
- **Others need from you:** `SopSearchResult`, which Shriyash and Faizan use.

### Story 07, day 1: Load SOPs, policies, past cases (#8)
- **Work in:** `backend/app/modules/retrieval (router.py reindex; add service code)`
- **Do:** Three ChromaDB collections from dataset/sops, dataset/policies and dataset/history.jsonl, using `core.models.embeddings()`; write `reindex()` (read `sops/`, then `index_file.publish()`); it runs in the separate SOP service.

### Story 08, day 3: Search (#9)
- **Work in:** `backend/app/modules/retrieval/service.py (search)`
- **Do:** Return the matching SOP and policy and up to two past cases. Say matched, weak or no_match.

## Faizan (@faizanparwez): What people see, and the reply
The login page, inbox, case page and review buttons, plus the draft reply.

- **You need:** Abhishek's list and case APIs. Use made-up data until they answer.
- **Others need from you:** Screens everyone demos with.

### Story 03, day 1: Inbox and case page (#4)
- **Work in:** `web/src/app, web/src/features`
- **Do:** Login page, inbox sorted by act_by with its reason, tabs Act now, Waiting, No reply needed, Restore button, case page with images.

### Story 09, day 3: Show the references (#10)
- **Work in:** `web/src/features`
- **Do:** Show SOP, policy and similar past cases, each labelled, with version and section.

### Story 11, day 3: Draft the reply (#12)
- **Work in:** `backend/app/modules/drafts/service.py (write_draft)`
- **Do:** Fill the template from reply_templates.json. Call Gemini only when none fits. No promises, no new amounts or dates.

## Shriyash (@shriyashsawant): Deciding the next step, and keeping the team moving
Rules that choose the action, the LangGraph flow, CI, deployment, and the daily stand-up.

- **You need:** `Analysis` from Pankaj and `SopSearchResult` from Vanik.
- **Others need from you:** `Recommendation`, a running app and GCP access.

### Story 10, day 3: Recommend the next action (#11)
- **Work in:** `backend/app/modules/decisions/service.py (recommend)`
- **Do:** Plain rules using dataset/sops/sop_rules.json. No model call. Never invent an action.

### Story 12, day 3: Routing (#13)
- **Work in:** `backend/app/modules/workflow (graph.py, nodes.py, router.py)`
- **Do:** The graph is wired. Connect the real steps and show three results: needs information, escalate, ready for review.

## Abhishek (@AbhisekBehura3012): Saving everything, and who may do what
The case record, the history, the review action and access checks. Sign-in is already in the base.

- **You need:** Nothing to start.
- **Others need from you:** The decision and history, the case lists, and routes to open a file and restore a case.

### Story 13, day 4: Review and approve (#14)
- **Work in:** `backend/app/modules/cases/service.py (check_review)`
- **Do:** Approve, edit, reject and choose another action, or escalate. Officer for disputes; agent for general queries and escalating. Old version is rejected.

### Story 14, day 4: Status and history (#15)
- **Work in:** `backend/app/modules/cases/service.py and router.py (case_history)`
- **Do:** `save_decision` as one transaction; history keeps the recommendation beside the decision. The store and graph saves are done.
