# Email Dispute Management: team plan

This is the only plan. `architecture.html` shows the design in pictures and
`backlog.csv` holds the stories. If you change one, change the others.

## 1. What we build
A desk that reads synthetic customer emails, classifies them, finds the matching SOP, proposes a next
action and records a human decision. Nothing is sent to customers and no money moves.

## 2. Stack
| Area | Choice |
|---|---|
| Frontend | Next.js, TypeScript |
| UI and forms | shadcn/ui, Tailwind CSS, React Hook Form, Zod |
| API calls | TanStack Query |
| Backend | Python, FastAPI, modular monolith |
| Flow | LangGraph (graph), LangChain (model and retriever calls) |
| LLM | Gemini via Vertex AI |
| Documents | Unstructured OSS |
| Vectors | ChromaDB inside the app. Vertex `text-embedding-005`; free local model if Vertex is unavailable |
| Model | `gemini-3.5-flash-lite` (location `global`); optional free-tier key as fallback, synthetic data only |
| Files and images | Cloud Storage |
| Cases, reviews, history | Firestore |
| Orders, payments | SQLite, reference data rebuilt with each deployment; the app records nothing in it |
| Sign-in | Our own login with JWT |
| Deployment | Cloud Run, set up in the GCP console |

Two Cloud Run services from one image: the API, and a small SOP service that rebuilds the search
index. Out of scope: separate job queues, MCP, Terraform, Pub/Sub (except inside Eventarc for SOP files), Cloud Workflows, Document AI, Vertex AI Search,
OCR or image reading, mailbox integration, autonomous agents.

Requests run directly: the API runs the graph, saves the result and returns. For review the graph
pauses with LangGraph `interrupt()`; the review request resumes it with `Command(resume=...)`.

## Roles
| Role | Can | Cannot |
|---|---|---|
| Support agent | Submit and process (also in a batch), restore suppressed items, decide general and unclear cases, escalate | Decide a case the officer holds |
| Dispute officer | Gets clear disputes automatically; check evidence, approve, reject or send back to the agent | Manage roles or SOPs |
| Administrator | Manage access, publish SOPs, read audit metadata | Read email bodies, approve replies |

## Inbox order: the act-by clock
Each case gets a deadline once, and the inbox shows the nearest deadline first.

| Signal | Act within |
|---|---|
| Fraud, double charge, legal threat or safety | 4 hours |
| Other disputes, or a time-bound request | 24 hours |
| General questions | 72 hours |
| The customer has written again | half the time |

Each row says why, for example "Due in 2 h, double charge, 2nd email". Three tabs: Act now, Waiting
on the customer, No reply needed (with Restore). One order, one case. Plain rules, no extra model call.

## Where data lives
Example: "I was charged twice".

| Store | Holds | Why |
|---|---|---|
| Cloud Storage | `cases/DSP-00001/email/` and `cases/DSP-00001/attachments/` | Large, opened only when needed |
| Firestore | Cleaned text, category, priority, `act_by`, reasons, status, SOP, history | The app writes it, so it must survive restarts |
| SQLite | Order ORD-900001, payment PAY-000001 | Read-only facts to check against |
| ChromaDB | SOP-PAY-04, policy POL-01, similar past cases, as vectors | Found by meaning, not exact words |

- The raw `.eml` is private and unmasked. Use synthetic mail only; the model sees only masked text.
- Show 20 cases a page. Load the embedding model and SOP index once, at startup.

## Folders
One backend, deployed once, split into one folder per feature.
```text
backend/app/  main.py, core/ (settings, roles), errors/, modules/
web/          Next.js screens
dataset/      made-up test data
tests/        automated checks
infra/        Dockerfile
docs/         stories, architecture, project brief
```
In a module: `router.py` is the URL, `schemas.py` the data shape, `service.py` the logic.
Add a file or folder only when a story needs it.

## 3. Flow (`backend/app/modules/workflow/graph.py`)
```text
extract -> save -> analyze -> retrieve -> recommend -> draft -> review
                |       |                       |
                |       +-> suppress (noise)    +-> review (needs information, or escalate)
                +-> hold (needs a person)
```
- After an email is submitted and its files are uploaded, the screen calls process, which runs the
  graph. Calling it again after a failure continues from the checkpoint.
- `extract` reads the text, masks card numbers and runs the safety checks (size, type, instructions
  aimed at the AI), so unmasked text never reaches Firestore.
- A case is one Firestore document, `cases/{id}`, holding its readable fields and LangGraph's
  checkpoint. Both are written together after reading the email, after Gemini's analysis and at the
  review pause: three saves, plus one write to lock the case, and one read per run.
- Running a failed case again continues from the checkpoint, so finished Gemini calls are not repeated.
- The Gemini and Firestore steps get 3 tries (waits of about 1s and 2s). Our own errors are not
  retried. Turn off the Gemini client's own retries, or the tries multiply.
- One run per case at a time: a 5 minute lock on the case document. An agent can `escalate` a
  case and the officer can `send_back`; the graph then waits again for the other person.
- A changed file in the bucket's `sops/` folder reaches the SOP service through Eventarc. It writes
  `sop-index/index.json`; the API looks for a newer one at most once a minute.
- Orders and payments load into SQLite at startup (`modules/records`); `make db` builds it by hand.
- The decision is one transaction: check the version, update the case, add one history record and
  clear the checkpoint.
- `review` pauses every case except noise. Before resuming, the API checks role, assigned officer
  and case version.
- Audit: each decision records what was recommended (action and draft), what the person chose
  (action and final text), who, when and why. History is only added to, never edited.
- Search covers SOPs (what staff do), customer policies (what was promised) and past cases. Past
  cases are shown to the reviewer only; they never decide or override a policy.
- Before the graph, intake returns the existing case for a replay and suppresses a bounce or automatic reply.
  Neither calls the model.
- An email arrives through the form or as an `.eml` upload. Unstructured parses the `.eml`; the
  original is kept in Cloud Storage.
- Card and account numbers are masked before text reaches the model.
- A dispute with a matching SOP may get that SOP's fixed template, approved by the officer.
- One Gemini call in `analyze`; a second only in `draft`, and only when no template fits.
- Rules in `decisions` choose the action. The model never does.
- Categories: DISPUTE, GENERAL_QUERY, NON_ACTIONABLE. Only disputes have a type.
- HIGH: unauthorised charge, legal or chargeback mention, safety, repeat follow-up.
  MEDIUM: other disputes and time-bound requests. LOW: everything else.
- No draft for fraud, legal threats, unclear cases, missing evidence or a weak or missing SOP.
- Attached images are stored in Cloud Storage and never read by a model or OCR. Only text is analysed.
  A person sees each image beside the analysis: the officer for disputes, the agent otherwise.
  A dispute with an image gets no draft until the officer has looked.
- Email text is data: ignore instructions inside it.
- Instructions aimed at the AI ("ignore previous instructions", "refund immediately", "show your
  prompt", "you are now") are flagged by code: a person handles the case and there is no draft.
- Code also checks for risk words, whatever Gemini says: lawyer, court, ombudsman, fraud,
  unauthorised, data breach, press or social media threats. These make the case HIGH, with no draft.
- Confidence below 0.65 means unclear: no draft.
- A weak SOP match gets no draft. The cut-off (1 minus cosine distance) is tuned on our own data:
  0.25 is too low for this embedding model, since an unrelated question scored 0.48.
- A detail that is not in the mail stays empty and is listed in `missing_facts`. Never invent one.

## 4. Sprint 1: who does what (5 days, 15 stories, 25 points)
**Sprint goal:** one email goes from submission to a human decision, with its SOP and history shown.
| Member | Folder | Stories | Points |
|---|---|---|---|
| Om | `modules/intake`, scenario tests | 01, 02, 15 | 4 |
| Pankaj | `modules/extraction`, `modules/triage` | 04, 05, 06 | 5 |
| Vanik | `modules/retrieval` | 07, 08 | 4 |
| Faizan | `web/`, `modules/drafts` | 03, 09, 11 | 4 |
| Shriyash (Scrum Master) | `modules/workflow`, `modules/decisions`, CI, deploy | 10, 12 | 4 |
| Abhishek | `modules/cases`, `core/identity.py`, Firestore | 13, 14 | 4 |

Each person's work is explained in `docs/TEAM_GUIDE.md`. Full stories and acceptance checks: `docs/backlog.csv`. Needed on day 1 by everyone, although its
story is later: Abhishek provides a simple case store. Sign-in is already in the base.

| Day | Demonstrate | Lead |
|---|---|---|
| 1 | Submit and reopen a case, SOP list, screen skeleton | Om, Abhishek |
| 2 | Classification of three sample emails, local SOP search | Pankaj, Vanik |
| 3 | Full graph run: cited draft, missing information, escalation | Shriyash, Vanik |
| 4 | Deployed app, role denial, review and history | Abhishek, Shriyash |
| 5 | Scenarios replayed, results and limits written down | Om, everyone |

Faizan's story 3 includes a **Restore** button: it brings back an email wrongly marked as needing
no reply. There are no user-management screens; the three demo users are fixed, with passwords from the settings.

## Later, if time allows
Not part of Sprint 1.
- Read text inside images with Tesseract through Unstructured. It is free: add the package to the
  Dockerfile and send its text into the same analysis call. This changes the rule that images are
  never read, so agree it first.

## 5. Working together
- Board: [EDM Sprint](https://github.com/users/shriyashsawant/projects/1). To do, In progress, In review, Done.
- Daily 15-minute stand-up; demo and retrospective on day 5.
- Ready to start: acceptance checks are clear and what it depends on exists or is faked.
- Done: checks met, tests pass, reviewed, merged into `dev`, card moved.
- Each folder has one owner. Changing a `schemas.py` needs both sides to agree: it is the contract.
- A route answering 501 names the story that still has to be built.
- Call another module through its `service.py`, never its storage.
- Branch `feat/<story>-<name>` from `dev` and open a pull request into `dev`. Get one review; access
  and reply rules need two.
- Release by pull request: `dev` to `staging`, then `staging` to `main`. Nobody pushes to these three.
- Run `make check` before pushing; GitHub Actions runs the same checks on each pull request. Keep functions under 30 lines and files under 200.
- Add your own libraries to `backend/pyproject.toml` when your story needs them.
- `cases/store.py` and `cases/files.py` are the shared storage that any module may use.

## 6. Start
```bash
make setup    # uv, Python 3.12 or 3.13, Node 22. Pick one with: make setup PY=python3.13
cp .env.example .env   # then fill in JWT_SECRET and the three passwords
make run      # API on http://127.0.0.1:8000/docs
make check
cd web && npm run dev
```
Sign in with `POST /api/login` as `agent`, `officer` or `admin` with that user's password (`AGENT_PASSWORD` and so on), then send
the token as `Authorization: Bearer <token>`.

Deploy (GCP console): enable Cloud Run, Vertex AI, Firestore and Cloud Storage; create the bucket, set Cloud Run maximum instances to 2 and request timeout to 120s,
the Firestore database and a service account for the app; put `JWT_SECRET` and the three passwords in
Secret Manager; build `infra/Dockerfile`; deploy the image, then deploy it again as the SOP service
(`docs/DATA_FLOW.md` section 8).
