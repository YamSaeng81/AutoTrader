# C2 G32 same-session duplicate-position audit

Date: 2026-12-05 KST  
Product source pin: `bf2514f5a6cf79196c5ad65de667baf5ebd27497`  
Independent review: `2d47a41d445804b71698f6efb566c2ca6a6aafff`

## Confirmed boundary

The preserved first-failure fixture creates a second `OPEN` position for the same LIVE session and coin, then sends the fill through `OrderSettlementService.observeAndApplyBuyFill`. It does not set `currentPositionId`, but LIVE has no such field, so that omission does not explain the failure. The failure follows from pinned `LiveTradingService.doOnRealtimePriceEvent`: it queries `PositionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus`, whose result type is `Optional<PositionEntity>`. With two matching OPEN rows, the repository query throws before `recordSlCheck` and before any stop predicate is evaluated. The handler catches the exception at `onRealtimePriceEvent`; the newly filled position remains unchecked. Invalidating the per-coin throttle alone cannot protect it.

The same source provides a list-returning query ordered by `openedAt`, and DYNAMIC already uses list lookup plus an explicit duplicate-row selection rule. A narrow review candidate can therefore evaluate each LIVE OPEN position with the existing per-position `stopHit` rule, preserving thresholds and predicates while avoiding the single-result exception. It would broaden coverage only when anomalous duplicate rows exist. Whether duplicate LIVE rows are reachable in the current runtime remains unproven; the test is a reproducible code-boundary case, not an assertion of an operational incident.

## Candidate action

Extended the isolated candidate generator to use the existing LIVE list query and check each matching OPEN position, while preserving the existing stop-loss predicate and failed-sell protection-line retention. It also logs the duplicate-row count and IDs so this anomalous state remains visible. The same-session duplicate-row H2 scenario passed 1/1 with skip0; latest test XML SHA-256 is `1db94c50642c986be1c950fe183b4fce33dcf349846a1458e505c93f932c7ea8`, guard SHA-256 is `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`, blocked external attempts 0. Full details are in `C2_G32_DUPLICATE_RESULT.json`. Current candidate patch SHA-256 is `d1400ad7bfd83106efc2d28102a2db5d25c9d666e16eb40613a69bd5e6f3131c`. It also preserves the first candidate-path test failure (1 failure, skip0) as a counterexample.

1. establishes a same-coin cache line from the first LIVE position;
2. creates a second OPEN row under that same session and ties a positive settlement fill to it;
3. confirms the pre-fill tick is throttle-delayed;
4. sends the committed fill, then verifies the next tick checks and moves the new row to `CLOSING`.

This is a review-only candidate against the pinned archive. It has not been applied to product source, accepted, imaged, or deployed. DYNAMIC's duplicate selection policy is unchanged. The first run of the corrected candidate fixture also failed at setup because `KRW-SAME-SESSION-...` exceeded the schema's 20-character coin column; that XML is retained separately and is not counted as a product-path result. The fixture was shortened to `KRW-DUP-...` before the successful run.

## Preserved evidence and source references

- Initial failing XML: `h2-settlement-invalidation-initial-failure.xml`; one test failed at the new-position CLOSING assertion.
- Corrected ordinary LIVE settlement run: `h2-new-position-invalidation-settlement.xml`.
- Existing duplicate-position policy test: pinned `web-api/src/test/java/com/cryptoautotrader/api/service/DynamicDuplicatePositionTest.java` documents a historical DYNAMIC duplicate incident and checks current-position selection.
- LIVE handler: pinned `web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java`, `doOnRealtimePriceEvent` / `recordSlCheck`.
- Repository methods: pinned `web-api/src/main/java/com/cryptoautotrader/api/repository/PositionRepository.java`, Optional and List query variants.

Observer-owned evidence is still required for LIVE reachability, WS/REST failover and recovery, actual `lastSlCheckAt` timing, and SELL failure follow-up. No production runtime is inferred from this offline reproduction.
