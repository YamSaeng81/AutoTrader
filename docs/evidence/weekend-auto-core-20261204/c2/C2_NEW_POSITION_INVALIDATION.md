# C2 G21 new-position protection-cache candidate

## Scope

`new-position-cache-invalidation.patch` is an offline review candidate against pinned product source `bf2514f5a6cf79196c5ad65de667baf5ebd27497`. It is not applied to this branch's product source, accepted, built into an image, or deployed. Current candidate patch SHA-256: `d1400ad7bfd83106efc2d28102a2db5d25c9d666e16eb40613a69bd5e6f3131c`.

The reproduced G21 window was: an existing same-coin LIVE position establishes the 5-second cache; a second OPEN position with stop 299.5 appears; a valid 299.4 tick crosses its stop but the old coin throttle returns before the second session receives an `lastSlCheckAt` update.

## Candidate behavior

- `OrderSettlementService.observeAndApplyBuyFill` emits `PositionExposureChangedEvent` only for a positive fill delta after its `REQUIRES_NEW` settlement transaction returns.
- Generic `OrderExecutionEngine.processFilledOrder` also schedules the event after commit for positive shared-pool BUY fills, covering the separate `handleBuyFill` path used for non-atomic/older fill accounting. DYNAMIC PAPER uses its existing `runAfterCommit` hook.
- LIVE and DYNAMIC listeners use `@TransactionalEventListener(AFTER_COMMIT, fallbackExecution=true)` and clear only their own protection-line cache and per-coin throttle markers.
- A per-coin generation token is captured before scanning. Invalidation increments the generation; an older scan cannot restore stale protection lines and clears its throttle markers so a later tick can refresh.
- Stop-loss percentages, predicates, and exit rules are unchanged.

## Verification

The patch was applied with `git apply --unidiff-zero` and hash-checked against a fresh archive of the pinned source. The zero-context format avoids whitespace in patch context lines; application was checked with `git apply --unidiff-zero --check`.

Prior candidate revision `079cd8eeaa6f38a6ff67ec90665390b2400d61e813889dd0e54fb9355a3a1484`, probe source SHA `24be4b5458dd1b18348a547741db1b63d59df18a56c2e2805d813d7423a0bba4`:

- Rechecked direct event invalidation, stale in-flight scan rejection, and positive settlement-service fill against the final listener wiring: 3/3 pass, 0 failures/errors/skips.
- Rechecked the generic non-atomic `processFilledOrder` LIMIT BUY path with a positive fill and a same-coin position in another LIVE session: 1/1 pass, 0 failures/errors/skips. The committed fill immediately clears the cache/throttle and the next price tick reaches the new stop.
- Both final test commands ran offline in isolated H2 scratch with exchange clients mocked and `NetworkIsolationGuard` installed: blocked external attempts 0; 3 permitted local JNDI nameserver probes per run. XML and guard summaries are retained beside this file.

These runs predate the current G32 change and are historical for the prior candidate. New independent review G32 identified a real candidate gap: duplicate OPEN rows in one LIVE session made the pinned single-result position lookup throw before `lastSlCheckAt` was recorded. The current candidate switches to the existing list query and applies the same stop predicate to each OPEN row, while logging the duplicate count and IDs for manual review. Targeted H2 for a same-session duplicate row plus committed settlement passed 1/1, skip0; the network guard blocked zero external attempts. Current-patch/source/result hashes and preserved failure iterations are in `C2_G32_DUPLICATE_RESULT.json`. The first current-patch attempt failed before exercising product behavior because its test coin exceeded the schema's `varchar(20)`; the corrected short fixture passed. The earlier expected-quantity error and selector attempts remain separately recorded in `C2_NEW_POSITION_INVALIDATION_RESULT.json`.

## Limits and next review

The current candidate covers the generic non-atomic fill method, committed settlement path, and the duplicate-LIVE-row follow-up in local probes, but this does not prove which duplicate/old-order paths are reachable in the live service. DYNAMIC REAL/PAPER full fill lifecycle is not established by these probes; its existing duplicate selector is unchanged. The checkout product tree differs from the operational pin. Observer evidence is still required for WS/REST failure and recovery, actual held-position SL-check timing, and sell-failure follow-up; the read scope is `../C2_READ_REQUEST.md`. A synchronous after-commit listener failure remains a low-probability review edge; no observed failure exists, and it does not alter stop-loss policy. Candidate remains unaccepted/unapplied; no image, deployment, or operational/server calls were made.
