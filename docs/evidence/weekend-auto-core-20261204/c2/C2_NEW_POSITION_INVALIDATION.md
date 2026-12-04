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


## G34 follow-up ? serialized LIVE sell intent (2026-12-05 04:11 KST)

- Claude's G34 question was made concrete with pinned-source isolated H2. The G32 candidate's per-row loop allowed `executeSessionSell` on both same-session duplicate rows. The engine's duplicate active-order rejection left the second row `CLOSING` although only one SELL order existed. Initial expected-2-sells and corrected expected-orphan-state probes are preserved as failures; they were not counted as passes.
- The candidate now queries active SELL states for the same LIVE session/coin and allows one stop-exit intent per handler pass. Once attempted, sibling stop-hit rows retain their protection lines and stay OPEN; a fresh invalidation/recheck while the first SELL remains active submits no sibling intent. Thresholds, predicates, DYNAMIC selection, and production checkout are unchanged.
- Final focused H2 passed 1/1, failures0/errors0/skips0, with `NetworkIsolationGuard` installed and blocked external attempts0 (three permitted local DNS/JNDI probes). Test XML SHA-256 `04d3755465e9b5720a5925ef0e767b13188e57c9ce0b590436c8a6130e0fe5b1`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`; candidate patch SHA-256 `cd594aedff1ee4a598dcf150f4d5dee85f2f0805dea1212c84f59d15a427651f`. See `C2_G34_DUPLICATE_SELL_RESULT.json`, `C2_G33_G34_REVIEW.md`, and preserved failure XMLs.
- This resolves the candidate's orphan-CLOSING state for the probe, not runtime reachability or duplicate-row quantity semantics. If rows represent additive tranches, serializing exits delays a separate tranche; if they overlap, even sequential exits may over-submit. Keep G34 acceptance blocked on owner/observer evidence. Candidate remains unaccepted/unapplied; no image/deployment or operational call.

## G34 follow-up ? pinned active order state parity (2026-12-05 04:15 KST)

- Compared the candidate's session/coin active SELL check with the pinned `OrderExecutionEngine.ACTIVE_STATES`; found missing `INTENT_READY`. Added it to the candidate and a focused H2 case where an existing ready SELL must keep a sibling LIVE position OPEN.
- Two focused cases passed 2/2, failures0/errors0/skips0; network guard installed, blocked external attempts0, three permitted local JNDI probes. Test source SHA-256 `3690325d9a0f40c3da2bcff89aa3c45615ca7ecbe649c910ccfa1f0f756b278e`; XML SHA-256 `ffeaf111628788e8405beea9444c2363ec68d033f2a6e4737b43ebb2b45c63dc`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`; patch SHA-256 `f1b321a45d74fcc71e866f50ee0ab04bba600ab22f7f1cfd9128bac58fd326b3`.
- Full result: `C2_G34_ACTIVE_INTENT_READY_RESULT.json`. This corrects the candidate's active-state list only; runtime reachability and duplicate-row quantity semantics still need owner/observer evidence. No product source/image/deploy/operational call.
