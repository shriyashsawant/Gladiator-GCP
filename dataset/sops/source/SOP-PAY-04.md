# SOP-PAY-04: Duplicate capture or repeated charge

**Document type:** Synthetic operational SOP for case-study demonstration  
**Version:** 1.0  |  **Effective:** 2026-12-24  |  **Owner:** Example Support Operations  |  **Review cycle:** 12 months

## Purpose and applicability
Use when two or more settled captures appear to relate to one order or service.

## Procedure
Match merchant, amount, currency, timestamps, order and processor transaction IDs. Distinguish separate authorizations, split shipments, subscriptions and pending holds from duplicate settled captures. Confirm one valid order/capture before recommending reversal.

## Required evidence
Payment ledger, processor capture IDs, order count, settlement state, customer statement excerpt, timestamps.

## Recommended outcome
If duplicate capture is confirmed, initiate reversal through the approved payment rail and record the reversal reference. If records conflict, route to Payments Review. Never promise a posting date outside the verified provider window.

## Escalation
Route suspected account takeover to Fraud immediately. Escalate unmatched settled captures or repeated failures to Payments Operations.

## Privacy, security and approval controls
Draft only; authorized payments staff approve adjustments. Never request full card number, PIN, CVV or OTP.

## Audit record
Record the case ID, source message and attachment references, policy version, evidence reviewed, decision owner, action taken, timestamps, customer communication and any processor/carrier/service reference. Preserve the original source and record corrections as new events.

## Retrieval tags
SOP-PAY-04; duplicate capture or repeated charge; email dispute; customer support; case management; review; evidence; routing
