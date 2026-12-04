# C2 independent review G33/G34 follow-up

Date: 2026-12-05 KST  
Product source pin: `bf2514f5a6cf79196c5ad65de667baf5ebd27497`  
Claude review: `793ca51f5b5511e7e96bad7ae8c6713111cdeef6`, reviewing core `80478ac9`

## G33 ??DYNAMIC duplicate-row parity (resolved by source review)

The review identifies a possible DYNAMIC parity gap, but the preserved pinned source does not establish the same failure as LIVE's single-result query. DYNAMIC uses the list query and `pickMonitoredPosition`: it deliberately selects `currentPositionId`, falling back to the oldest OPEN row, and logs duplicates. The pinned normal REAL reservation path sets `currentPositionId` to the newly opened position before commit; the PAPER fill path also sets it to the created position. The cache-invalidation candidate clears DYNAMIC protection lines and throttle after committed positive exposure changes, so the next tick reselects from current database state.

The pinned handler also uses the list query plus `pickMonitoredPosition`, so the LIVE single-result exception is statically excluded for DYNAMIC. The candidate's ordinary committed-fill event invalidates DYNAMIC cache/throttle and the next tick reselects from current database state. A legacy/non-atomic DYNAMIC fill that leaves a stale pointer, and current runtime reachability of duplicate rows, remain unverified. No source-backed counterexample was confirmed. Do not widen DYNAMIC to submit exits for every row: that would change its documented current-position accounting rule. Any lifecycle edge still needs a pinned probe or observer-owned evidence.

## G34 ? duplicate LIVE rows and sell-intent state

An isolated H2 reproduction confirmed a candidate-side state defect. With two OPEN rows for one LIVE session/coin, both stop predicates fired. The exchange/API mock saw one SELL submission, but both rows became `CLOSING`; only one order row existed. The second row had no sell intent. This follows the pinned method order: `markClosingWithSellIntent` first calls `markClosingIfOpen`, then `prepareIntent`; duplicate-order rejection can therefore leave the second row CLOSING without an order.

The review-only candidate now permits one matching LIVE SELL intent at a time. When another matching intent is active, a stop-hit sibling remains OPEN and its existing protection line is retained. The isolated H2 probe passed 1/1 (skip0): exactly one SELL order existed, its linked row was CLOSING, the sibling stayed OPEN, and an invalidation/recheck while the SELL remained active created no second order. XML SHA-256 `04d3755465e9b5720a5925ef0e767b13188e57c9ce0b590436c8a6130e0fe5b1`; network guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`; candidate patch SHA-256 `cd594aedff1ee4a598dcf150f4d5dee85f2f0805dea1212c84f59d15a427651f`. Details and failed iterations are in `C2_G34_DUPLICATE_SELL_RESULT.json` and adjacent fixtures.

This fixes the orphan-CLOSING behavior in the candidate only. It does not resolve whether duplicate LIVE rows represent additive independently purchased exposure or overlapping accounting. A serialized later exit could still be wrong if rows overlap, and delaying a separate tranche could be wrong if each row is additive. Current runtime reachability and quantity semantics remain owner/observer questions. No speculative consolidation or threshold/strategy change is made; candidate remains unaccepted/unapplied.

## Disposition

- G33: same single-result exception ruled out by pinned list-query/selector source; possible stale-pointer lifecycle remains unverified, DYNAMIC selection policy unchanged.
- G34: candidate orphan-CLOSING counterexample is fixed and focused-tested, but duplicate-row accounting/runtime semantics remain unresolved; review-only pending a decision/evidence.
- No tests/builds were run for this static review. No product checkout, runtime, image, or deployment changed; operational calls: 0.

### G34 follow-up ? include the pinned `INTENT_READY` state (2026-12-05 04:15 KST)

Static comparison found the candidate's active SELL list omitted `INTENT_READY`, although the pinned `OrderExecutionEngine.ACTIVE_STATES` contains `PENDING`, `INTENT_READY`, `SUBMITTING`, `UNKNOWN`, `SUBMITTED`, and `PARTIAL_FILLED`. Added that state to the review-only guard and added an H2 case with an existing `INTENT_READY` SELL plus an OPEN sibling. Both focused cases passed 2/2, skip0; NetworkIsolationGuard blocked external attempts0 (three local DNS/JNDI probes). XML SHA-256 `ffeaf111628788e8405beea9444c2363ec68d033f2a6e4737b43ebb2b45c63dc`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`; updated patch SHA-256 `f1b321a45d74fcc71e866f50ee0ab04bba600ab22f7f1cfd9128bac58fd326b3`. See `C2_G34_ACTIVE_INTENT_READY_RESULT.json`. This closes the state-list omission in the offline candidate; duplicate-row reachability and quantity semantics remain unresolved, so candidate remains unaccepted/unapplied.
## G35/G36 Claude review audit (2026-12-05)

- Inspected review commit `f78502970906bfb71b538c728f11a7686c351451` against core `9962f2fc`; the commit changes only review README/progress metadata. It identifies G35 as a pre-existing fail-closed condition, not a candidate regression: unresolved active SELL states (especially `UNKNOWN`) reject later SELL intents for the same session/coin, leaving sibling protection rows OPEN. No evidence supports aging out or canceling such intents; doing so could duplicate an exchange-side order. Do not add TTL/release/retry policy without observer evidence and owner decision.
- G36 is a low-severity query-cost concern in the isolated candidate: it loads all session orders every protection scan and filters by coin/side/active state. Not a confirmed correctness counterexample. No production patch or candidate policy change made.
- Added the missing observation detail to the existing prepared-only request: capture the active SELL intent/order state and created/updated times, exchange/client order IDs, quantity, reconciliation/cancel result, sibling position state/protection-line retention, and the subsequent actual SL-check timestamp. Keep this within the already approved read-only observer batch; this Codex worker did not request/perform runtime calls.
- Re-read actual `maintenance-claim-candidate-20261204/ROOT_RESULT.md`; SHA-256 remains `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`, matching the historical `ROOT_SHA256SUMS` entry. The review branch is evidence only and was not merged.
- No tests/builds rerun. No operational calls, image, or deployment. C2 candidate remains unaccepted; G34 quantity/reachability and G35 recovery semantics still need owner/observer evidence.

### G36 follow-up — bounded active-SELL exists query (2026-12-05)

The isolated candidate no longer materializes every order for a LIVE session on each protection pass. It now calls the already-present pinned `OrderRepository.existsBySessionKindAndSessionIdAndCoinPairAndSideAndStateIn` method with the same session, coin, SELL side, and six active states. This changes only the review-candidate generator/patch; production checkout remains untouched.

A fresh archive of source pin `bf2514f5a6cf79196c5ad65de667baf5ebd27497` was patched and compiled offline. The focused H2 cases for a pending active SELL and `INTENT_READY` SELL both passed (2/2, failures/errors/skips 0). `NetworkIsolationGuard` was installed; blocked external attempts 0; three permitted local DNS/JNDI probes. XML, guard, patch, generator, source and repository blob hashes are recorded in `C2_G36_ACTIVE_QUERY_RESULT.json`. This does not measure a database query plan or production load. The pre-G36 candidate patch and manifest are preserved separately.

G36's obvious full-session materialization concern is addressed in the review candidate. G34 quantity/reachability and G35 unresolved-active-SELL recovery semantics remain owner/observer dependencies; candidate is not accepted or applied.

### Shared active-state source follow-up (2026-12-05)

Claude's G36 review confirmed the broad-query concern was fixed and noted that the candidate still duplicated the six active states from `OrderExecutionEngine`. The pinned engine declares the list private, so the isolated candidate changes only its visibility to package scope and passes `OrderExecutionEngine.ACTIVE_STATES` into the existing selective repository query. No state values, strategy rules, thresholds, or order behavior were changed. Fresh pinned-source H2: the pending-Sell and INTENT_READY sibling-protection cases passed 2/2, skip0, external attempts0 (3 local DNS/JNDI probes). Evidence and hashes are in `C2_G37_SHARED_ACTIVE_STATES_RESULT.json`. This is candidate-only, not a product acceptance or runtime proof.

### G35 follow-up — all pinned active SELL states (2026-12-05)

- Added a disposable H2 matrix probe against the existing review-only candidate. It iterates the exact six `OrderExecutionEngine.ACTIVE_STATES` from source pin `bf2514f5a6cf79196c5ad65de667baf5ebd27497`: `PENDING`, `INTENT_READY`, `SUBMITTING`, `UNKNOWN`, `SUBMITTED`, and `PARTIAL_FILLED`.
- For each state, a stop-hit OPEN sibling remains OPEN, no additional SELL is emitted while the matching intent exists, and the sibling protection line remains in the candidate cache. The single matrix test passed (1/1; failures/errors/skips 0). `NetworkIsolationGuard` was installed; external attempts 0; local DNS/JNDI probes 3. Result, XML, guard, build log, and reproducible generator are in `C2_G35_ACTIVE_SELL_MATRIX_RESULT.json` and adjacent `h2-g35-active-sell-matrix-*` files.
- The first `git apply --check` setup attempt failed because the saved candidate patch has zero-context hunks; it stopped before test execution. Re-applying with `--unidiff-zero` succeeded in the disposable scratch tree. Both attempts are recorded in the result JSON.
- This confirms only fail-closed sibling protection in the isolated review candidate. It does not establish production reachability or define UNKNOWN resolution, TTL, cancellation, or retry. No product source, server, image, or deployment changed; operational calls remain 0. G34 quantity/reachability and G35 runtime recovery still require observer/owner evidence.

### Independent review round 46 — core 9aad07d1

Claude review `0f567cb01da9a480c7f108d7b4c3951841671209` confirms the six-state matrix evidence and the executed/reproduction generator hashes. It found no new code counterexample. G35 remains open because the matrix demonstrates consistent fail-closed blocking, not a bounded resolution, alert, or recovery for a long-lived active SELL. No Java rerun or candidate-policy change was made.
