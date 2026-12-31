# Code guide: every file in plain words

Read it in this order: **the idea, one email's journey, then the folders.**
For diagrams that show the flow when you hover, open [`architecture.html`](architecture.html) in a browser.

## The idea

Customers email complaints. The application turns each email into a **case**, hides private numbers,
finds the company rule that applies, suggests the next step, and waits for **a person** to decide.
It never sends an email or moves money.

It is one Python application (a "modular monolith"). Each folder in `backend/app/modules/` does one job.

## One email's journey

```
intake  ->  extraction  ->  triage  ->  retrieval  ->  decisions  ->  drafts  ->  a person
saves it    reads files     asks Gemini finds the      if/else        fills a     approves
+ masks     + masks         what kind?  company rule   rules          template
```
`workflow` runs these steps in order. `cases` stores the result.

## Start here

| File | What it does |
|---|---|
| `main.py` | Starts the application: connects every router, loads the order records, serves the web page |
| `gateway.py` | The public door: serves the screen and passes only listed requests to the private backend |

## `core/`: tools everyone uses

| File | What it does |
|---|---|
| `settings.py` | All settings (passwords, bucket, model names), read from environment variables |
| `identity.py` | The three roles. Creates the sign-in token and checks it on every request (`require`) |
| `request_log.py` | One log line for every API request: who, what and how it ended |
| `safety.py` | Browser protection headers and the request size limit |
| `masking.py` | Hides private numbers and credentials. `mask_for_model` also hides labelled names and addresses |
| `models.py` | Chooses Vertex AI or local embeddings for search |
| `gemini.py` | Connects to Gemini, applies safety settings, checks JSON and handles provider errors |
| `status.py` | The stages of a case |
| `storage.py` | The Cloud Storage bucket |

**In short:** Every request is checked for who you are, and private numbers are hidden by one rule.

## `errors/`: how failures look

| File | What it does |
|---|---|
| `codes.py` | The list of error names |
| `domain.py` | `AppError`, the application's own error |
| `handlers.py` | Turns an error into a clean reply. It never repeats what the customer sent |
| `temporary.py` | Says whether an error is worth retrying (timeout or server error) |

## `modules/auth/`: signing in

| File | What it does |
|---|---|
| `router.py` | `POST /api/login` |
| `service.py` | Checks the three demo users and returns a token valid for 8 hours |
| `throttle.py` | After 20 wrong passwords in a minute, that address must wait |
| `schemas.py` | The shape of the request and the reply |

## `modules/intake/`: an email comes in

| File | What it does |
|---|---|
| `router.py` | Three doors: a typed email, an `.eml` upload, an extra document |
| `eml.py` | Splits an `.eml` into sender, subject, text and attachments (at most 10) |
| `documents.py` | Adds a file to a case that already exists |
| `file_checks.py` | Is the file a known type and small enough? |
| `noreply.py` | Is this an auto-reply or delivery failure? |
| `service.py` | Creates the case: saves the files and masks the text |

**In short:** The same email twice gives the same case, because the case ID is made from its content.

## `modules/cases/`: the case itself

Read them in this order.

| File | What it does |
|---|---|
| `schemas.py` | **What** a case, a review and a history entry look like. Lists the statuses |
| `router.py` | The addresses: list, open, history, restore, download a file |
| `service.py` | **Who** may see a case, and reading it |
| `review.py` | What a person does: approve, edit, reject, pass it on, restore |
| `views.py` | What the case page receives: the case plus what was found |
| `store.py` | Picks where records are kept: `firestore_store.py`, or `memory_store.py` for local runs. `store_rules.py` holds what both follow |
| `files.py` | Where the files are kept: `cases/{id}/email/` and `cases/{id}/attachments/` |

**In short:** Two people cannot decide the same case: the save checks the version number.

## `modules/extraction/`: reading the files

| File | What it does |
|---|---|
| `readers.py` | One reader each for text, email, Word and PDF |
| `service.py` | Masks and checks what was read, for upload previews and for the whole case |
| `schemas.py` | The result: the pieces of text, and whether a person must look |

A person must look when a file is scanned, damaged, too long, or tries to give the AI orders.

## `modules/guardrails/` checks incoming text

| File | What it does |
|---|---|
| `service.py` | `screen(text)` checks a normalized copy and returns the flags together |
| `injection.py` | Detects instructions aimed at the AI |
| `risk.py` | Detects fraud, legal and safety risks |

## `modules/triage/`: what kind of email is it?

| File | What it does |
|---|---|
| `schemas.py` | The agreed answer: category, dispute type, priority, missing facts, summary, and the yes/no facts the rules need |
| `service.py` | Coordinates screening, classification, validation and priority |
| `prompt.py` | Holds the classification instructions for Gemini |
| `request.py` | Checks the combined evidence, masks it and limits the request size |
| `validation.py` | Verifies the summary, order references, missing fields and source quotes |
| `rules.py` | Sets priority and the deadline. Fixed rules, no AI |

## `modules/retrieval/`: finding the company rule (RAG)

| File | What it does |
|---|---|
| `service.py` | Reads the SOPs, policies and past cases, splits them by heading, and searches them |
| `dense.py` | Ranks each document by its three best passages, and puts a whole rule back together |
| `index_file.py` | Saves the search index as one file and reloads it when it changes |
| `schemas.py` | The result: matched, weak or no match, with the passages found |
| `router.py` | Admin only: rebuild the index |
| `events.py` | Rebuilds the index when Google reports an SOP file changed. Not deployed |

**In short:** We search by meaning, only within the right dispute type, and say 'no match' rather than guess.

## `modules/decisions/`: what to do next

| File | What it does |
|---|---|
| `service.py` | Plain if/else rules. The first that fits wins. No AI |
| `schemas.py` | The result: status, action, reason, sources |

Order of the rules: unsure that it needs no reply → possible fraud (escalate) → the email gives the AI orders → facts missing →
facts unclear → no clear SOP → the SOP's action.

## `modules/records/` and `modules/drafts/`

| File | What it does |
|---|---|
| `records/repository.py` | Made-up orders and payments in SQLite, to check a claim such as "charged twice" |
| `drafts/service.py` | Empty for now (EDM-11). It will write the reply for a person to approve |
| `drafts/schemas.py` | The shape of a draft |

## `modules/workflow/`: running the steps (LangGraph)

| File | What it does |
|---|---|
| `graph.py` | The map: which step follows which, and which are retried (3 tries) |
| `nodes.py` | One small function per step. `review` pauses with `interrupt` |
| `service.py` | Start or continue a run, resume after a decision, reset when a file is added |
| `checkpoint.py` | Saves progress inside the case document, so a failed run continues where it stopped |
| `state.py` | The data passed from step to step |
| `record.py` | Turns those results into the fields shown on screen |
| `audit.py` | The history entry saying what the AI did and which rules it used |
| `router.py` | `POST /process` and `POST /reviews` |

**In short:** The graph stops and waits for a person. Their decision resumes it.

## `web/src/`: the screens (Next.js)

| File | What it does |
|---|---|
| `app/page.tsx` | Sign-in screen or desk, with the top bar |
| `features/auth/login-form.tsx`, `session.ts` | Sign in, read the role from the token, and keep the token in the browser until it expires or the person signs out |
| `features/cases/desk.tsx` | The inbox page layout |
| `features/cases/use-desk.ts` | Loads cases and sends process, restore and decisions |
| `features/cases/email-intake.tsx` | Upload one or many `.eml` files, or write one in a pop-up |
| `features/cases/inbox.tsx`, `inbox-rules.ts` | The tabs, the sort menu and one page of 10 cases; the server sorts and picks them |
| `features/cases/case-detail.tsx` | One case: masked text, next step, files |
| `features/cases/decision-panel.tsx`, `history.tsx` | Approve, edit, reject or pass on, and who did what |
| `features/cases/process-new.tsx` | One button that processes every new email, on all pages |
| `features/cases/history.tsx`, `history-reason.tsx` | Who did what; the AI's rules and past cases are folded away |
| `features/cases/classification.tsx`, `progress.tsx`, `case-labels.ts` | What the AI decided, and how far the case has got |
| `features/cases/source-references.tsx` | The SOPs, policy and past cases behind a case |
| `features/cases/case-actions.ts` | Which buttons a person is offered |
| `features/admin/admin-panel.tsx` | The administrator's one button: rebuild the search index |
| `features/cases/attachment.tsx`, `attachment-download.ts` | Show and download a file |
| `features/cases/status-badge.tsx`, `types.ts` | The status label, shared types |
| `app/providers.tsx`, `lib/query-client.ts` | Caching of what was loaded |
| `lib/api-client.ts` | Every call to the backend, with the token |

## Everything else

| Folder | What it holds |
|---|---|
| `dataset/` | All made-up data. See its `README.md` |
| `tests/` | Automatic checks. `evaluation/` compares against the expected answers |
| `demo/` | Scripts and sample emails for showing the project |
| `infra/Dockerfile` | Packs the app for Cloud Run |
| `.github/workflows/ci.yml` | Runs the checks on every pull request |
