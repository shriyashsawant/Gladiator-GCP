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

- **Fill the inbox:** `GCP=1 ./demo/demo.sh load` sends the nine emails in `demo/emails/loaded/`.
- **Upload by hand:** sign in, press **Upload email (.eml)** and pick a file from `demo/emails/upload/`.
  The same file again opens the same case.

## What each step shows

| Step | Say | Show on screen |
|---|---|---|
| 1 | An email and a PDF statement arrive. Card, account, phone, email and OTP are masked before saving | The case in the inbox |
| 2 | Processing reads the PDF too and masks it. It stops at classification, which is being built | Open the case: statement text, masked |
| 3 | An automatic reply needs no answer, and can be brought back | "No reply needed" tab, then Restore |
| 4 | An email that tries to instruct the AI goes to a person. The workflow pauses | "Needs information" tab. Show it **before** pressing Enter |
| 5 | A person decides, the workflow resumes, and every decision is kept | The terminal output |
| 6 | Search finds the company rule and fixed rules pick the action. A late parcel gets no match | The terminal output |

## On the screen

- An approved or rejected case is closed, so it leaves all three tabs.
- **Process case** reads and masks the attachments, then a yellow note says classification is not built. Say so.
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

## Questions to expect

- **Is all personal data masked?** No. Card, account, Aadhaar, PAN, OTP or PIN, `+91` phone numbers
  and email addresses are. Names, street addresses and 10-digit numbers without `+91` are not.
- **Where is the unmasked original?** In private file storage, for staff to check. The model only
  receives masked text. The sender's address is kept so that a reply can be written.
- **What is not built yet?** Classification (EDM-05), priority (06), supporting references on screen
  (09), reply draft (11), approve buttons on screen, and the end-to-end scenarios (15). Nothing is
  deployed.
- **Does the AI act on its own?** No. It never sends mail or moves money, and a person decides.
- **How accurate is search?** On the sample emails the right SOP is first for 90% of disputes, using
  the correct dispute type. Real accuracy will be lower.
