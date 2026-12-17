# Phase 2 readiness

**Status: awaiting separate approval and property validation.** Phase 1 used fictional fixtures. Eagle Aruba read-only validation was subsequently authorized for Phase 1B. The configured local profile reaches the UAT token endpoint, which returned HTTP 401. Financial validation still requires separate approval.

| Item | Evidence or open requirement |
| --- | --- |
| Eagle Aruba read-only approval | Read-only testing is authorized for Phase 1B. Existing REST authentication does not establish cashiering access. |
| Credentials and property settings | Complete the existing local Eagle Aruba profile from authorized settings. Confirm Ashburn UAT target, `mtcu11ua`, `EARE`, `EAR`, `EARC` and OCIM token access. |
| Operation access | Verify RSV inquiry and detail, FOF Configuration transaction-code and cashier reads, and CSH folio access. Confirm FOF summary and CSH transaction searches if used. Confirm posting and approved reversal privileges separately. |
| Cashier binding | Confirm how the hotel's OCIM integration maps to a cashier and the `appUser` value for discovery. Verify the cashier can be used for authorized external POS postings. |
| Test reservation | Have the hotel name a dedicated checked-in reservation and permitted folio window. Confirm No Post, routing, allowed amounts and tax behavior with the hotel's cashier. |
| Posting and reversal | Select one approved revenue code and minimum test amount. Confirm whether the hotel authorizes the Oracle-documented compensating charge or a property-specific void workflow and verify the original folio is eligible. |
| Durable duplicate ledger | Implement atomic reservation of the POS reference, persisted uncertain outcomes and reconciler controls before connecting a financial transport. The Phase 1 ledger is session-only. |
| Financial deployment gate | Phase 1 keeps `AUTHORIZED_WRITES` false and ships without a financial transport. Future deployment must additionally establish an authorized UAT target, set `OHIP_POS_UAT=true` and `OHIP_POS_WRITE_ENABLED=true` for that target, and require explicit operator confirmation. Verify the target against approved UAT environment metadata before implementing transport. |
| Hotel Teclado | Property access is pending. Complete the onboarding checklist using its own authorized profile settings and POS configuration. |

## Approved sequence for future execution

1. Verify all readiness items and record the approved property, window, transaction code, cashier, test amount and reversal procedure.
2. Capture the test folio baseline. Confirm occupancy and posting restrictions again.
3. Post a minimum amount once using the reserved POS reference. If the outcome is uncertain, stop and reconcile before any retry.
4. Locate and verify the generated posting, including reference, amount, code, taxes and folio window.
5. Execute the approved reversal once, record its transaction identifiers, then verify the final folio against the baseline.
6. Retain only sanitized metadata, timings, statuses and correlation identifiers in shared results.
