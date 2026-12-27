# SOP-BILL-07: Amount mismatch at checkout

**Document type:** Synthetic operational SOP for case-study demonstration  
**Version:** 1.0  |  **Effective:** 2026-01-01  |  **Owner:** Example Support Operations  |  **Review cycle:** 12 months

## Purpose and applicability
Use when the customer alleges that checkout and final billed amounts differ.

## Procedure
Reconstruct the price from the versioned quote, item quantities, shipping, taxes, discounts, currency conversion and final capture. Compare the customer artifact timestamp with the server-side quote. Identify whether the difference is a display, tax, shipping or capture issue.

## Required evidence
Order ID, quote snapshot/version, checkout time, item lines, discount, taxes, delivery charge and capture record.

## Recommended outcome
If a discrepancy is confirmed, calculate the exact delta and request an adjustment through the approved process. If customer and server evidence conflict, assign manual review with both artifact timestamps.

## Escalation
Escalate unexplained price changes, missing quote snapshots or jurisdictional tax uncertainty to Billing.

## Privacy, security and approval controls
Do not promise a credit until the source records and policy basis are confirmed.

## Audit record
Record the case ID, source message and attachment references, policy version, evidence reviewed, decision owner, action taken, timestamps, customer communication and any processor/carrier/service reference. Preserve the original source and record corrections as new events.

## Retrieval tags
SOP-BILL-07; amount mismatch at checkout; email dispute; customer support; case management; review; evidence; routing
