# SOP-ORD-02: Order modification before dispatch

**Document type:** Synthetic operational SOP for case-study demonstration  
**Version:** 1.0  |  **Effective:** 2026-12-24  |  **Owner:** Example Support Operations  |  **Review cycle:** 12 months

## Purpose and applicability
Use when a customer requests an order change.

## Procedure
Check current fulfillment lock state, modification cutoff, inventory and payment delta. If locked, explain only allowed cancel/reorder options.

## Required evidence
Order ID, fulfillment state, requested change, inventory and payment state.

## Recommended outcome
Confirm a modification only after system success. Keep existing order unchanged if request cannot be completed.

## Escalation
Escalate payment delta errors, locked-order exception or partial shipment.

## Privacy, security and approval controls
Do not promise successful modification based only on order age.

## Audit record
Record the case ID, source message and attachment references, policy version, evidence reviewed, decision owner, action taken, timestamps, customer communication and any processor/carrier/service reference. Preserve the original source and record corrections as new events.

## Retrieval tags
SOP-ORD-02; order modification before dispatch; email dispute; customer support; case management; review; evidence; routing
