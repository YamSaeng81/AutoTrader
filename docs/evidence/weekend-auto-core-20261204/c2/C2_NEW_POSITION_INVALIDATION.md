# C2 G21 new-position protection-cache candidate

## Scope

`new-position-cache-invalidation.patch` is an offline review candidate against pinned product source `bf2514f5a6cf79196c5ad65de667baf5ebd27497`. It is not applied to this branch's product source, accepted, built into an image, or deployed. Current candidate patch SHA-256: `079cd8eeaa6f38a6ff67ec90665390b2400d61e813889dd0e54fb9355a3a1484`.

The reproduced G21 window was: an existing same-coin LIVE position establishes the 5-second cache; a second OPEN position with stop 299.5 appears; a valid 299.4 tick crosses its stop but the old coin throttle returns before the second session receives an `lastSlCheckAt` update.

## Candidate behavior

- `OrderSettlementService.observeAndApplyBuyFill` emits `PositionExposureChangedEvent` only for a positive fill delta after its `REQUIRES_NEW` settlement transaction returns.
- Generic `OrderExecutionEngine.processFilledOrder` also schedules the event after commit for positive shared-pool BUY fills, covering the separate `handleBuyFill` path used for non-atomic/older fill accounting. DYNAMIC PAPER uses its existing `runAfterCommit` hook.
- LIVE and DYNAMIC listeners use `@TransactionalEventListener(AFTER_COMMIT, fallbackExecution=true)` and clear only their own protection-line cache and per-coin throttle markers.
- A per-coin generation token is captured before scanning. Invalidation increments the generation; an older scan cannot restore stale protection lines and clears its throttle markers so a later tick can refresh.
- Stop-loss percentages, predicates, and exit rules are unchanged.

## Verification

The patch was applied with `git apply --unidiff-zero` and hash-checked against a fresh archive of the pinned source. The zero-context format avoids whitespace in patch context lines; application was checked with `git apply --unidiff-zero --check`.

Final candidate patch `079cd8eeaa6f38a6ff67ec90665390b2400d61e813889dd0e54fb9355a3a1484`, probe source SHA `24be4b5458dd1b18348a547741db1b63d59df18a56c2e2805d813d7423a0bba4`:

- Rechecked direct event invalidation, stale in-flight scan rejection, and positive settlement-service fill against the final listener wiring: 3/3 pass, 0 failures/errors/skips.
- Rechecked the generic non-atomic `processFilledOrder` LIMIT BUY path with a positive fill and a same-coin position in another LIVE session: 1/1 pass, 0 failures/errors/skips. The committed fill immediately clears the cache/throttle and the next price tick reaches the new stop.
- Both final test commands ran offline in isolated H2 scratch with exchange clients mocked and `NetworkIsolationGuard` installed: blocked external attempts 0; 3 permitted local JNDI nameserver probes per run. XML and guard summaries are retained beside this file.

Earlier candidate revisions also had passing focused tests; their hashes and outcomes are separated in `C2_NEW_POSITION_INVALIDATION_RESULT.json` and are not presented as final-patch runs. The first settlement-path fixture failed because two positions shared one session; the corrected fixture uses separate sessions. The first G29 follow-up had a wrong expected quantity (expected 19.6 instead of 10.8); its failure XML is retained, and the corrected final-patch run passed. Two selector invocations used the checkout as cwd and found no tests; one prototype compile failed before tests. Those do not count as test results.

## Limits and next review

The final candidate covers the generic non-atomic fill method and the committed settlement path in local probes, but this does not prove which old-order/non-atomic paths are reachable in the live service. DYNAMIC REAL/PAPER full fill lifecycle is not established by these probes. The checkout product tree differs from the operational pin. Observer evidence is still required for WS/REST failure and recovery, actual held-position SL-check timing, and sell-failure follow-up; the read scope is `../C2_READ_REQUEST.md`. A synchronous after-commit listener failure remains a low-probability review edge; no observed failure exists, and it does not alter stop-loss policy. Candidate remains unaccepted/unapplied; no image, deployment, or operational/server calls were made.
