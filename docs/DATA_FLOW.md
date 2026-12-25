# Data flow, person by person

For each of us: what comes **in**, what we **read**, what we **write**, what goes **out**, and where it
is **stored**. `PLAN.md` is the plan; `TEAM_GUIDE.md` lists the stories.

## The chain
```text
Om -> Pankaj -> Vanik -> Shriyash -> Faizan -> a person -> Abhishek
files   text      rules     action      draft     decides     history
        + facts
```

## Where data lives
| Store | Holds | Read with | Write with |
|---|---|---|---|
| Cloud Storage `cases/{id}/` | Original email and attachments | `google-cloud-storage` | `google-cloud-storage` |
| Firestore `cases/{id}` | The case and its checkpoint | `get_store().get(id)` | `get_store().write(id, fields)` |
| Firestore `cases/{id}/history` | Decisions | Abhishek's history route | `save_decision` only |
| SQLite `/tmp/edm.db` | Orders, payments, demo users | `find_order(path, order_id)` | Never (rebuilt at start) |
| ChromaDB, inside the app | SOPs, policies, past cases | `retrieval.search` | Built at start |

**Inside the graph you do not save anything.** Return your result; the checkpoint saver writes it.
```python
from app.modules.cases.store import get_store
case = get_store().get("DSP-00001")          # a dict, or None
get_store().write("DSP-00001", {"assigned_to": "officer"})   # replaces only these fields
```
`write` replaces the fields you name and keeps the rest.

Agree these names before day 1, because two people depend on each:
- Files: `cases/{id}/original.eml`, `cases/{id}/message.txt` (a form submission), and attachments by
  their file name. There is no storage helper yet; Om writes it and Pankaj uses it.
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
