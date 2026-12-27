# Data

All of it is made up, for building and testing the application. It is not for training a model.

```
dataset/
  rag/        what search reads (the bucket has the same folders)
    sops/       39 internal SOPs, as PDF: how staff handle a case
    policies/   8 customer policies, as PDF: what the company promises
    history/    40 past resolved cases
  rules/      what decides an action: rules per SOP, approved reply wording, roles
  records/    orders, payments and deliveries to check facts against
  samples/    600 incoming emails and sample attachment text: the input
  golden/     the expected answers: 600 outcomes and 14 end-to-end scenarios
  sources/    editable text of the PDFs; not read by the application
```

| Question | File |
|---|---|
| What should the system answer? | `golden/expected_outcomes.jsonl`. Never send it to the model |
| What do I demonstrate? | `golden/acceptance_scenarios.jsonl` |
| Which emails are held out for the final check? | `golden/test_ids.txt` |
| What may each action do, and who approves? | `rules/sop_rules.json` |

**Sample, development and test emails.** `samples/emails.jsonl` holds all 600. Those listed in
`golden/test_ids.txt` (about a fifth) are the test set; the rest are for building and tuning.
Emails with the same text are always on the same side. The answers were generated with the data and
no person has checked them, and many emails follow the same pattern, so real accuracy will be lower.

**Changing a policy.** Edit it in `sources/policies/`, then run
`python3 dataset/sources/make_policy_pdfs.py` (needs Google Chrome).
