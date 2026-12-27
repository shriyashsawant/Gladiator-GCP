# What search reads

| Folder | Holds | List of documents |
|---|---|---|
| `sops/` | 39 SOP PDFs | `sops/sop_index.json` |
| `policies/` | 8 customer policy PDFs | `policies/policy_index.json` |
| `history/` | 40 past cases | `history/history.jsonl` |

Only files named in a list are indexed. `sop_handbook.pdf` is the SOPs in one file for people to read.

`rules/sop_rules.json` says which dispute types each SOP covers, and search only looks at those.
SOPs with no dispute type are for general questions. No SOP covers a late or lost parcel, so the
delivery SOP is used only when the order records show the order as delivered.

These are case-study examples, not production policies.
