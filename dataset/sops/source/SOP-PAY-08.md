# SOP-PAY-08: Installment or payment-plan mismatch

**Document type:** Synthetic operational SOP for case-study demonstration  
**Version:** 1.0  |  **Effective:** 2026-12-24  |  **Owner:** Example Support Operations  |  **Review cycle:** 12 months

## Purpose and applicability
Use when selected installment terms differ from the captured or issuer-posted payment.

## Procedure
Inspect checkout selection, request payload, merchant authorization response and issuer conversion. Identify the system boundary where the plan changed. Do not equate a merchant one-time capture with issuer statement presentation without checking.

## Required evidence
Order, selected plan, authorization payload/response, processor reference, issuer evidence and timestamps.

## Recommended outcome
Route to Payments Specialist; provide confirmed findings and issuer contact guidance if conversion is issuer-controlled.

## Escalation
Escalate missing request payload, duplicate debit or plan conversion failure.

## Privacy, security and approval controls
Never guarantee issuer installment conversion or fee waivers.

## Audit record
Record the case ID, source message and attachment references, policy version, evidence reviewed, decision owner, action taken, timestamps, customer communication and any processor/carrier/service reference. Preserve the original source and record corrections as new events.

## Retrieval tags
SOP-PAY-08; installment or payment-plan mismatch; email dispute; customer support; case management; review; evidence; routing
