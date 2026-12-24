# SOP-SUB-03: Subscription cancellation and renewal charge

**Document type:** Synthetic operational SOP for case-study demonstration  
**Version:** 1.0  |  **Effective:** 2026-12-24  |  **Owner:** Example Support Operations  |  **Review cycle:** 12 months

## Purpose and applicability
Use when a renewal occurs after the customer says a subscription was cancelled.

## Procedure
Compare cancellation request and confirmation timestamps with renewal job creation, authorization and capture. Check timezone, grace period, plan status and channel. Separate cancellation from refund eligibility.

## Required evidence
Subscription ID, cancellation event and source, renewal schedule, authorization/capture IDs, amount, plan terms.

## Recommended outcome
If cancellation was effective before billable renewal under the applicable terms, disable future renewals and submit eligible reversal. Confirm final state.

## Escalation
Escalate event-order conflicts, failed cancellation workflows and repeated renewals to Subscription Operations.

## Privacy, security and approval controls
Do not claim cancellation or refund is complete before the system state confirms it.

## Audit record
Record the case ID, source message and attachment references, policy version, evidence reviewed, decision owner, action taken, timestamps, customer communication and any processor/carrier/service reference. Preserve the original source and record corrections as new events.

## Retrieval tags
SOP-SUB-03; subscription cancellation and renewal charge; email dispute; customer support; case management; review; evidence; routing
