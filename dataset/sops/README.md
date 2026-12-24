# SOP and policy library

This RAG knowledge base contains 39 synthetic operational policy records, 39 individual searchable PDFs, a combined handbook PDF, and `sop_index.json`. These are case-study examples, not production policies.

Case `retrieval.sop_ids` values resolve through the JSON catalog. Index source Markdown or PDF text and preserve SOP ID/version in citations.

`sop_rules.json` holds required evidence, allowed actions and approver per SOP. `reply_templates.json` holds the approved reply wording; SOPs with `reply_allowed: false` have none. A person fills the placeholders from verified records. No SOP covers a late or lost parcel, so those cases expect `no_match` and a hold.

## Included policies

- **SOP-PAY-04 - Duplicate capture or repeated charge**: [pdf/SOP-PAY-04.pdf](pdf/SOP-PAY-04.pdf) and [source/SOP-PAY-04.md](source/SOP-PAY-04.md)
- **SOP-FRAUD-02 - Unrecognized or unauthorized transaction**: [pdf/SOP-FRAUD-02.pdf](pdf/SOP-FRAUD-02.pdf) and [source/SOP-FRAUD-02.md](source/SOP-FRAUD-02.md)
- **SOP-BILL-07 - Amount mismatch at checkout**: [pdf/SOP-BILL-07.pdf](pdf/SOP-BILL-07.pdf) and [source/SOP-BILL-07.md](source/SOP-BILL-07.md)
- **SOP-REF-03 - Refund not received**: [pdf/SOP-REF-03.pdf](pdf/SOP-REF-03.pdf) and [source/SOP-REF-03.md](source/SOP-REF-03.md)
- **SOP-DEL-05 - Delivered scan but parcel not received**: [pdf/SOP-DEL-05.pdf](pdf/SOP-DEL-05.pdf) and [source/SOP-DEL-05.md](source/SOP-DEL-05.md)
- **SOP-CLAIM-06 - Damaged or defective item claim**: [pdf/SOP-CLAIM-06.pdf](pdf/SOP-CLAIM-06.pdf) and [source/SOP-CLAIM-06.md](source/SOP-CLAIM-06.md)
- **SOP-SUB-03 - Subscription cancellation and renewal charge**: [pdf/SOP-SUB-03.pdf](pdf/SOP-SUB-03.pdf) and [source/SOP-SUB-03.md](source/SOP-SUB-03.md)
- **SOP-FEE-02 - Unexpected or undisclosed fee**: [pdf/SOP-FEE-02.pdf](pdf/SOP-FEE-02.pdf) and [source/SOP-FEE-02.md](source/SOP-FEE-02.md)
- **SOP-REF-05 - Partial or short refund**: [pdf/SOP-REF-05.pdf](pdf/SOP-REF-05.pdf) and [source/SOP-REF-05.md](source/SOP-REF-05.md)
- **SOP-FUL-04 - Wrong item or fulfillment mismatch**: [pdf/SOP-FUL-04.pdf](pdf/SOP-FUL-04.pdf) and [source/SOP-FUL-04.md](source/SOP-FUL-04.md)
- **SOP-PROMO-03 - Promotion or cashback not credited**: [pdf/SOP-PROMO-03.pdf](pdf/SOP-PROMO-03.pdf) and [source/SOP-PROMO-03.md](source/SOP-PROMO-03.md)
- **SOP-PAY-08 - Installment or payment-plan mismatch**: [pdf/SOP-PAY-08.pdf](pdf/SOP-PAY-08.pdf) and [source/SOP-PAY-08.md](source/SOP-PAY-08.md)
- **SOP-SEC-01 - Account compromise and disputed order**: [pdf/SOP-SEC-01.pdf](pdf/SOP-SEC-01.pdf) and [source/SOP-SEC-01.md](source/SOP-SEC-01.md)
- **SOP-RET-07 - Unexpected charge linked to return or replacement**: [pdf/SOP-RET-07.pdf](pdf/SOP-RET-07.pdf) and [source/SOP-RET-07.md](source/SOP-RET-07.md)
- **SOP-INV-02 - Invoice or tax calculation challenge**: [pdf/SOP-INV-02.pdf](pdf/SOP-INV-02.pdf) and [source/SOP-INV-02.md](source/SOP-INV-02.md)
- **SOP-SVC-09 - Service outage credit request**: [pdf/SOP-SVC-09.pdf](pdf/SOP-SVC-09.pdf) and [source/SOP-SVC-09.md](source/SOP-SVC-09.md)
- **SOP-DISP-01 - Existing dispute status and evidence request**: [pdf/SOP-DISP-01.pdf](pdf/SOP-DISP-01.pdf) and [source/SOP-DISP-01.md](source/SOP-DISP-01.md)
- **SOP-DEL-01 - Routine delivery status inquiry**: [pdf/SOP-DEL-01.pdf](pdf/SOP-DEL-01.pdf) and [source/SOP-DEL-01.md](source/SOP-DEL-01.md)
- **SOP-INV-01 - Invoice copy request**: [pdf/SOP-INV-01.pdf](pdf/SOP-INV-01.pdf) and [source/SOP-INV-01.md](source/SOP-INV-01.md)
- **SOP-PLAN-01 - Plan and service information**: [pdf/SOP-PLAN-01.pdf](pdf/SOP-PLAN-01.pdf) and [source/SOP-PLAN-01.md](source/SOP-PLAN-01.md)
- **SOP-ACCT-02 - Saved address update**: [pdf/SOP-ACCT-02.pdf](pdf/SOP-ACCT-02.pdf) and [source/SOP-ACCT-02.md](source/SOP-ACCT-02.md)
- **SOP-PAY-01 - Supported payment method information**: [pdf/SOP-PAY-01.pdf](pdf/SOP-PAY-01.pdf) and [source/SOP-PAY-01.md](source/SOP-PAY-01.md)
- **SOP-RET-01 - Return window and initiation information**: [pdf/SOP-RET-01.pdf](pdf/SOP-RET-01.pdf) and [source/SOP-RET-01.md](source/SOP-RET-01.md)
- **SOP-SEC-03 - Password reset assistance**: [pdf/SOP-SEC-03.pdf](pdf/SOP-SEC-03.pdf) and [source/SOP-SEC-03.md](source/SOP-SEC-03.md)
- **SOP-PROD-04 - Product compatibility and package contents**: [pdf/SOP-PROD-04.pdf](pdf/SOP-PROD-04.pdf) and [source/SOP-PROD-04.md](source/SOP-PROD-04.md)
- **SOP-SVC-02 - Appointment scheduling and rescheduling**: [pdf/SOP-SVC-02.pdf](pdf/SOP-SVC-02.pdf) and [source/SOP-SVC-02.md](source/SOP-SVC-02.md)
- **SOP-WARR-01 - Warranty coverage information**: [pdf/SOP-WARR-01.pdf](pdf/SOP-WARR-01.pdf) and [source/SOP-WARR-01.md](source/SOP-WARR-01.md)
- **SOP-LOC-01 - Location and holiday hours**: [pdf/SOP-LOC-01.pdf](pdf/SOP-LOC-01.pdf) and [source/SOP-LOC-01.md](source/SOP-LOC-01.md)
- **SOP-ORD-02 - Order modification before dispatch**: [pdf/SOP-ORD-02.pdf](pdf/SOP-ORD-02.pdf) and [source/SOP-ORD-02.md](source/SOP-ORD-02.md)
- **SOP-LOY-01 - Loyalty points and redemption**: [pdf/SOP-LOY-01.pdf](pdf/SOP-LOY-01.pdf) and [source/SOP-LOY-01.md](source/SOP-LOY-01.md)
- **SOP-TECH-03 - Routine app troubleshooting**: [pdf/SOP-TECH-03.pdf](pdf/SOP-TECH-03.pdf) and [source/SOP-TECH-03.md](source/SOP-TECH-03.md)
- **SOP-GIFT-02 - Gift card balance and expiry**: [pdf/SOP-GIFT-02.pdf](pdf/SOP-GIFT-02.pdf) and [source/SOP-GIFT-02.md](source/SOP-GIFT-02.md)
- **SOP-ACCT-05 - Order history export**: [pdf/SOP-ACCT-05.pdf](pdf/SOP-ACCT-05.pdf) and [source/SOP-ACCT-05.md](source/SOP-ACCT-05.md)
- **SOP-TRIAGE-01 - Insufficient detail or unclear complaint**: [pdf/SOP-TRIAGE-01.pdf](pdf/SOP-TRIAGE-01.pdf) and [source/SOP-TRIAGE-01.md](source/SOP-TRIAGE-01.md)
- **SOP-TRIAGE-02 - Unspecified cancellation or change request**: [pdf/SOP-TRIAGE-02.pdf](pdf/SOP-TRIAGE-02.pdf) and [source/SOP-TRIAGE-02.md](source/SOP-TRIAGE-02.md)
- **SOP-CREDIT-02 - Promised account credit not found**: [pdf/SOP-CREDIT-02.pdf](pdf/SOP-CREDIT-02.pdf) and [source/SOP-CREDIT-02.md](source/SOP-CREDIT-02.md)
- **SOP-BILL-01 - General billing statement inquiry**: [pdf/SOP-BILL-01.pdf](pdf/SOP-BILL-01.pdf) and [source/SOP-BILL-01.md](source/SOP-BILL-01.md)
- **SOP-PAY-02 - Unrecognized charge lookup**: [pdf/SOP-PAY-02.pdf](pdf/SOP-PAY-02.pdf) and [source/SOP-PAY-02.md](source/SOP-PAY-02.md)
- **SOP-REF-01 - Refund status inquiry**: [pdf/SOP-REF-01.pdf](pdf/SOP-REF-01.pdf) and [source/SOP-REF-01.md](source/SOP-REF-01.md)
