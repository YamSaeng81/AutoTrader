# C2 G21 new-position protection-cache candidate

## Scope

`new-position-cache-invalidation.patch` is an offline review candidate against pinned product source `bf2514f5a6cf79196c5ad65de667baf5ebd27497`. It is not applied to this branch's product source, accepted, built into an image, or deployed. Patch SHA-256: `651d78b024fcbf17131d7d9439ecebd90b1144942bf4352f2778e984de826139`.

The reproduced G21 window was: an existing same-coin LIVE position establishes the 5-second cache; a second OPEN position with stop 299.5 appears; a valid 299.4 tick crosses its stop but the old coin throttle returns before the second session receives an `lastSlCheckAt` update.

## Candidate behavior

- `OrderSettlementService.observeAndApplyBuyFill` emits `PositionExposureChangedEvent` only for a positive committed fill delta. Its `REQUIRES_NEW` settlement transaction returns before the event is published.
- DYNAMIC PAPER publishes the same event through its existing `runAfterCommit` helper.
- The matching LIVE or DYNAMIC listener clears that service's protection-line cache and per-coin throttle markers. Stop-loss percentages, predicates, and exit rules are unchanged.
- A per-coin generation token is captured before the event handler scan. An invalidation increments it; a scan using an older token cannot store its stale protection-line snapshot and clears its throttle marker so the next tick can refresh.

## Verification

The patch was applied with `git apply --unidiff-zero` and hash-checked against a fresh archive of the pinned source. The zero-context format avoids whitespace in patch context lines; its application was also checked with `git apply --unidiff-zero --check`. Two targeted H2 tests ran in isolated scratch roots with exchange clients mocked and the existing `NetworkIsolationGuard` installed:

- committed exposure invalidation for LIVE and DYNAMIC: 1 test, 1 pass, 0 failures/errors/skips.
- stale in-flight scan cannot overwrite an invalidated cache: 1 test, 1 pass, 0 failures/errors/skips.

Both summaries report 0 blocked external attempts; each records 3 permitted local JNDI nameserver probes. XML and guard summaries are retained beside this file. Two earlier Gradle selectors ran from the checkout instead of the scratch root and found no tests; one prototype compile failed because the Dynamic helper lacked the generation parameter. None is counted as a test. After correcting those issues, the two listed scratch tests passed.

## Limits and next review

The H2 tests publish `PositionExposureChangedEvent` directly to exercise cache invalidation; they do not prove that the settlement service emits the event in a full order/fill lifecycle. The change has not been applied to the current core product tree, whose service files differ from the operational pin. WS/REST failure and recovery, actual held-position SL-check timing, and sell-failure follow-up still need the separate observer evidence in `C2_READ_REQUEST.md`. Review the event wiring and full lifecycle before accepting the candidate. No operational or server calls were made.
