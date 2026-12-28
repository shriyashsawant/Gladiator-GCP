# Demo

## Start (two terminals, from the repository root)

```
./demo/demo.sh start     # terminal 1: the app, at http://127.0.0.1:8000
./demo/demo.sh run       # terminal 2: press Enter before each step
```

Sign in on the screen as `agent`, with `AGENT_PASSWORD` from `.env`. Reload the page after a step.

By default cases are kept in memory, so restarting the app clears them. Vertex AI is real and needs
`gcloud auth application-default login`. To save into Firestore and the bucket, put `GCP=1` in front
of both commands. That leaves demo cases in the real database.

All names and numbers in the demo are made up.

## Emails for the screen

- **Fill the inbox** with `GCP=1 ./demo/demo.sh load` after starting the app in GCP mode.
  It sends the 69 emails in `demo/emails/loaded/` with 82 embedded attachments.
  For an in-memory demo, start and load without `GCP=1`.
- **Upload by hand:** sign in, press **Upload .eml files** and pick one or more from `demo/emails/upload/`.
  These 27 emails contain 37 attachments. The loader skips this folder.
  Uploading the same bytes again opens the same case. More than 10 attachments is refused.
- **Write by hand:** press **Write an email** and fill in the pop-up.

The files include 64 PDFs, 43 PNGs and 12 text attachments across both folders.
Some PDFs are scans. Open them manually. The date in the email is when it was written.
The inbox records when it was imported. Replies with new content create separate cases,
even if their email headers reference the same conversation.

### Examples to open

| Email numbers | What to compare |
|---|---|
| Loaded 10 and 47 | Two posted debits versus a pending alert and a single posted payment |
| Loaded 12 | Two garments in one pickup, a single credit and a chat transcript |
| Loaded 17 and 21, 40 and 51 | Follow-ups that change what the customer needs |
| Manual 70 and 72 | A closed chat and two settled charges versus a payment still pending |
| Manual 79 | A customer who cannot tell which document belongs to the order |
| Manual 82 and 93 | A refund with an active delivery and a cancellation the customer wants to undo |
| Manual 88 | A short message where the only evidence is a scanned page |

Treat these as unlabelled inbox examples. Read the original message and check the files before
deciding what happened. The sample orders are reusable lookup records, so the same order number
can appear in a different scenario in the offline dataset.

## What each step shows

| Step | What happens | Show on screen |
|---|---|---|
| 1 | An email and a PDF statement arrive. Card, account, phone, email and OTP are masked before saving | The case in the inbox |
| 2 | Processing reads the PDF too and masks it. It stops at classification, which is being built | Open the case: statement text, masked |
| 3 | An automatic reply needs no answer, and can be brought back | "No reply needed" tab, then Restore |
| 4 | An email that tries to instruct the AI goes to a person. The workflow pauses | "Needs information" tab. Show it **before** pressing Enter |
| 5 | A person decides, the workflow resumes, and every decision is kept | The terminal output |
| 6 | Search finds the company rule and fixed rules pick the action. A late parcel gets no match | The terminal output |

## On the screen

- An approved or rejected case is closed, so it leaves all three tabs.
- Attachment text shows, masked, as soon as the email is uploaded.
- **Process case** reads the email and attachments, then a yellow note says classification is not built.
- **Get file** on `original.eml` shows the private numbers. That is the protected original for staff.

## How one email flows

```
upload -> extract text -> classify -> search SOPs -> recommend -> draft -> a person decides
          (masks PII)     EDM-05      (Vertex AI)    (if/else)    EDM-11   (LangGraph pause)
```

| Part | Code (`backend/app/`) | In one line |
|---|---|---|
| Upload | `modules/intake/` | Checks the file, keeps the original, makes one case per email |
| Masking | `core/masking.py` | One list of patterns for private numbers |
| Extract | `modules/extraction/` | Unstructured and pypdf turn files into text. No OCR |
| Workflow | `modules/workflow/graph.py` | The LangGraph steps, retries and the review pause |
| Saving | `modules/workflow/checkpoint.py` | One Firestore document per case holds its progress |
| Search | `modules/retrieval/` | SOP and policy PDFs in ChromaDB, filtered by dispute type |
| Rules | `modules/decisions/` | Plain if/else. No AI |
| Review | `modules/cases/` | Who may decide, and the history |

## Limits

- **Is all personal data masked?** No. Card, account, Aadhaar, PAN, OTP or PIN, `+91` phone numbers
  and email addresses are. Names, street addresses and 10-digit numbers without `+91` are not.
- **Where is the unmasked original?** In private file storage, for staff to check. The model only
  receives masked text. The sender's address is kept so that a reply can be written.
- **What is not built yet?** Classification (EDM-05), priority (06) and the end-to-end scenarios (15).
  Nothing is deployed. The reference blocks, draft and decision buttons appear once a case is classified.
- **Does the AI act on its own?** No. It never sends mail or moves money, and a person decides.
- **How accurate is search?** The right SOP came first for 90 of 101 held-out emails
  (`docs/EVALUATION.md`).