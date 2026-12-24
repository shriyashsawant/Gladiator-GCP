# SOP-FRAUD-02: Unrecognized or unauthorized transaction

**Document type:** Synthetic operational SOP for case-study demonstration  
**Version:** 1.0  |  **Effective:** 2026-01-01  |  **Owner:** Example Support Operations  |  **Review cycle:** 12 months

## Purpose and applicability
Use when the customer says a transaction was not authorized or account/card compromise is suspected.

## Procedure
Treat explicit denial as a high-priority security signal. Check transaction state, channel and device indicators. Start the approved containment and identity-verification flow. Preserve event and case references. Do not infer consent from a successful authentication event alone.

## Required evidence
Transaction ID, amount, time, payment rail, account security events, customer denial, device/session indicators available to authorized staff.

## Recommended outcome
Route immediately to the Fraud queue. Tell the customer how to use verified card/account controls. Follow the issuer dispute process and share only confirmed case status.

## Escalation
Immediate escalation for active compromise, ongoing unauthorized activity, exposed credentials or imminent settlement.

## Privacy, security and approval controls
Never ask for passwords, OTP, CVV or full card number by email. Restrict security evidence to authorized roles.

## Audit record
Record the case ID, source message and attachment references, policy version, evidence reviewed, decision owner, action taken, timestamps, customer communication and any processor/carrier/service reference. Preserve the original source and record corrections as new events.

## Retrieval tags
SOP-FRAUD-02; unrecognized or unauthorized transaction; email dispute; customer support; case management; review; evidence; routing
