# C2 independent review G33/G34 follow-up

Date: 2026-12-05 KST  
Product source pin: `bf2514f5a6cf79196c5ad65de667baf5ebd27497`  
Claude review: `793ca51f5b5511e7e96bad7ae8c6713111cdeef6`, reviewing core `80478ac9`

## G33 — DYNAMIC duplicate-row parity (resolved by source review)

The review identifies a possible DYNAMIC parity gap, but the preserved pinned source does not establish the same failure as LIVE's single-result query. DYNAMIC uses the list query and `pickMonitoredPosition`: it deliberately selects `currentPositionId`, falling back to the oldest OPEN row, and logs duplicates. The pinned normal REAL reservation path sets `currentPositionId` to the newly opened position before commit; the PAPER fill path also sets it to the created position. The cache-invalidation candidate clears DYNAMIC protection lines and throttle after committed positive exposure changes, so the next tick reselects from current database state.

The pinned handler also uses the list query plus `pickMonitoredPosition`, so the LIVE single-result exception is statically excluded for DYNAMIC. The candidate's ordinary committed-fill event invalidates DYNAMIC cache/throttle and the next tick reselects from current database state. A legacy/non-atomic DYNAMIC fill that leaves a stale pointer, and current runtime reachability of duplicate rows, remain unverified. No source-backed counterexample was confirmed. Do not widen DYNAMIC to submit exits for every row: that would change its documented current-position accounting rule. Any lifecycle edge still needs a pinned probe or observer-owned evidence.

## G34 — multiple LIVE sell intents on duplicate rows

The G32 candidate iterates every matching LIVE OPEN row, logs duplicate IDs, applies the existing per-row stop predicate, and may call `executeSessionSell` for more than one row in the same event. Each sell intent carries that row's position ID and size and uses the existing atomic OPEN-to-CLOSING guard. This can produce multiple intents for one coin in a tick when multiple rows independently cross their stop.

The preserved evidence does not tell whether duplicate LIVE rows represent additive independently purchased exposure or overlapping/duplicated accounting for one exposure. Those cases require opposite handling: selling each row can be correct for additive exposure, while could over-submit for duplicated exposure; selecting only one can leave an independently held tranche unprotected. The product invariant and runtime reachability are not established by the offline G32 fixture. Therefore no speculative strategy change or automatic consolidation is made. Keep G34 open for owner decision or observer evidence that establishes the row/quantity accounting semantics.

## Disposition

- G33: same single-result exception ruled out by pinned list-query/selector source; possible stale-pointer lifecycle remains unverified, DYNAMIC selection policy unchanged.
- G34: concrete candidate behavior with unresolved exposure semantics; candidate remains review-only pending a decision/evidence.
- No tests/builds were run for this static review. No product checkout, runtime, image, or deployment changed; operational calls: 0.
