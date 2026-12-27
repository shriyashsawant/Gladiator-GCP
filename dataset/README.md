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

**For a live inbox**, use the [demo emails](../demo/README.md#emails-for-the-screen).
There are 69 preload emails and 27 manual uploads. The 84 additions have no answer key.
They include contradictory evidence, short replies, forwarded history, mixed Hindi and English,
and cases where the customer changes their mind. The actual files are embedded in the emails.

**For offline evaluation**, `samples/emails.jsonl` has 576 distinct messages plus 24 intentional
redeliveries. Each replay reuses the original message ID and content. The sample ID identifies
the delivery. `golden/test_ids.txt` keeps the existing held-out split.
Read only `app_request` as input. Keep `test_setup`, sample IDs and expected answers out of prompts.

Join `samples/attachment_text.jsonl` by `fixture_id`. There are 402 deliveries with simulated
document text, 18 with image evidence for a person to inspect, and 180 with no attachment.
The JSONL contains references, not file bytes. Order IDs link to `records/orders.jsonl`.

The wording and some payment amounts changed. The original machine-generated answers are
unchanged and still need human review, especially when a short reply needs context.
Compare predictions against the evidence before treating a disagreement as a model error.
The 40 scenario groups have equal numbers of deliveries, so their frequency does not estimate
the mix in a real inbox.

**Changing a policy.** Edit it in `sources/policies/`, then run
`python3 dataset/sources/make_policy_pdfs.py` (needs Google Chrome).
