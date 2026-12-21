# FD17 2차 — `COMPOSITE_MTF_BTC_STRICT` 실행 레지스트리 퇴역 및 `TEST_TIMED` 죽은 실전 UI 제거 (2026-12-21)

- **선행 근거 (운영 DB 실측):** [usage-readonly.txt](../fd17-strategy-review-20261221/usage-readonly.txt) (`2026-12-21 13:20:19 KST`, READ ONLY + ROLLBACK, 보호 `#522..587` 성과 0조회)
- **코드 변경 커밋:** 백엔드 `122ca266` (Antigravity) · 프런트엔드 `2fa0e05f` (Claude, [FE_NOTES.md](FE_NOTES.md))
- **운영 영향:** Flyway 0건 · 매매 판단/실행 로직 0변경 · 운영 서버(`be4701d5`, `LIVE #217`·`DYNAMIC #96`) 미변경

## 1. 퇴역·보존 확정 내역 (`STRATEGY_REVIEW_PLAN.md` §3 준수)

| 대상 키 | 운영 DB 실측 | 2차 조치 | 과거 DB 호환성 |
|---|---|---|---|
| **`COMPOSITE_MTF_BTC_STRICT`** | LIVE/DYN/PAPER RUNNING `0`, 보유 `0`, 보호 66 미포함, 마지막 로그 `2026-08-24` (4개월 정지) | **`CompositePresets` 실행 등록 제거 + `RangeRegimeGate` 분기 제거** (LIVE·DYNAMIC REAL/PAPER·백테스트 신규 생성 전면 차단, `/api/v1/strategies` 목록 미노출) | `StrategyCatalog`(`LEGACY_HIDDEN`, `DEPRECATED`, `implemented=false`) + FE `types.ts` 유지 → 과거 세션·로그 조회 정상 |
| **`TEST_TIMED`** | LIVE/DYN/PAPER 세션 `0`, 로그 `0`, 백테스트 `0` | **`trading/page.tsx`의 죽은 실전 `🧪 테스트 세션` 버튼·폼·배너 제거** (서버가 `DEPRECATED`로 거절하던 오동작 UI 해소) | 백엔드 `TEST_TOOL` 목록 분리·`types.ts` 호환 유지 |
| **`H4_SQUEEZE_BREAKOUT`** | 세션 `0`, 로그 `0`, 백테스트 `64건` | 12-14 검증 재현용 백테스트 구현 보존, LIVE·DYNAMIC REAL 차단 유지, FE `types.ts` 표시 호환 추가 | 보존 |
| **`COMPOSITE_MOMENTUM_ICHIMOKU`** | PAPER `RUNNING` 2건 (`13:15` 로그) | **삭제 불가(유지)** | 보존 |
| **`COMPOSITE_MTF_MOMENTUM_CLOSED`** | **보호 66세션 21 RUNNING + 1 STOPPED** | **절대 삭제 불가(보존)** | 보존 |

## 2. 로컬 검증 결과

- **Backend (`:core-engine:test` + `:web-api:test --offline`):** `StrategyBehaviourFingerprintTest`, `SupertrendStrictHtfNoOpTest`, `BWalkForwardRunner`(26종=풀 18+제외 8), `StrategyStrictDeprecatedAndListStatusTest`(과거 DB 행 직접 저장 후 조회 가능 + 신규 PAPER/REAL 차단), `Fd17StrategyRetirementGuardTest`, `StrategyLiveStatusRegistryTest`, `StrategyCatalogTest`(구현 26종 1:1 + 퇴역 1종) **전원 PASS (`BUILD SUCCESSFUL`)**.
- **Frontend (`crypto-trader-frontend`):** `npm test` **201/201 PASS** (`fd17RetirementUi.test.mjs` 포함) · `npx tsc --noEmit` 0오류 · `npm run build` PASS.
