# C2 G21 new-position protection-cache candidate

## Scope

`new-position-cache-invalidation.patch` is an offline review candidate against pinned product source `bf2514f5a6cf79196c5ad65de667baf5ebd27497`. It is not applied to this branch's product source, accepted, built into an image, or deployed. Patch SHA-256: `c8bb4ba32320624ed366a669bcd2278ef65a6a157f5f8dcf48e087fd667eeb0f`.

The reproduced G21 window was: an existing same-coin LIVE position establishes the 5-second cache; a second OPEN position with stop 299.5 appears; a valid 299.4 tick crosses its stop but the old coin throttle returns before the second session receives a `lastSlCheckAt` update.

## Candidate behavior

- `OrderSettlementService.observeAndApplyBuyFill` emits `PositionExposureChangedEvent` only for a positive committed fill delta. Its `REQUIRES_NEW` settlement transaction returns before the event is published.
- DYNAMIC PAPER publishes the same event through its existing `runAfterCommit` helper.
- The matching LIVE or DYNAMIC listener clears that service's protection-line cache and per-coin throttle markers. Stop-loss percentages, predicates, and exit rules are unchanged.
- A per-coin generation token is captured before the event handler scan. An invalidation increments it; a scan using an older token cannot store its stale protection-line snapshot and clears its throttle marker so the next tick can refresh.

## Verification

The patch was applied with `git apply --unidiff-zero` and hash-checked against a fresh archive of the pinned source. The zero-context format avoids whitespace in patch context lines; its application was also checked with `git apply --unidiff-zero --check`.

- Earlier candidate patch `5f55adc39c85b4788c6ca49dccf6014996abe25b593c6f5918fbc8e97a022eba`: direct LIVE+DYNAMIC event invalidation, 1/1 pass; stale in-flight scan rejection, 1/1 pass. The final patch's five production-file hashes are identical; only the probe source changed.
- Final patch `c8bb4ba32320624ed366a669bcd2278ef65a6a157f5f8dcf48e087fd667eeb0f`: positive LIVE fill through `OrderSettlementService.observeAndApplyBuyFill` invalidates a new same-coin stop line, 1/1 pass, 0 failures/errors/skips. Probe source SHA-256: `80e5185105e1b964f73bab3bed45e9d70ce98f272510cf1e6e7f9a1ac6c2f327`.
- The first settlement-path probe used two positions in one session and failed 1/1 to exercise the cross-session throttle case. Its XML and guard summary are retained; the corrected probe uses separate sessions with the same coin and passes.

All successful summaries report 0 blocked external attempts and 3 permitted local JNDI nameserver probes each. Two earlier Gradle selectors ran from the checkout instead of the scratch root and found no tests; one prototype compile failed because the Dynamic helper lacked the generation parameter. Those build attempts did not execute tests. Full counts and artifact hashes are in `C2_NEW_POSITION_INVALIDATION_RESULT.json`.

## Limits and next review

The final H2 candidate now exercises the positive LIVE settlement-event lifecycle, but does not establish DYNAMIC REAL/PAPER full lifecycle behavior. The change has not been applied to the current core product tree, whose service files differ from the operational pin. WS/REST failure and recovery, actual held-position SL-check timing, and sell-failure follow-up still need the separate observer evidence in `../C2_READ_REQUEST.md`. Review the event wiring and full lifecycle before accepting the candidate. No operational or server calls were made.
