# FD17 1차 — 12-21 전략 검토·정리 마일스톤 (분류·차단 일관성 + 운영 DB 사용 확인 준비)

- 작성: 2026-12-21, 로컬 구현·로컬 시험만 수행. 운영 SSH·배포·커밋은 하지 않음.
- 기준: [STRATEGY_REVIEW_PLAN.md](../../STRATEGY_REVIEW_PLAN.md) §3 — 운영 DB 사용 확인 전에는 구현 클래스·enum·과거 키를 삭제하지 않는다.
- 이번 1차 판정 범위: **코드 삭제 0건.** 분류 고정, 신규 실자금 생성 차단 확인, 2차 삭제 선행 조건 정리까지만 한다.

## 1. 전체 27키 분류표

현 사용처는 코드 기준이다(운영 DB 실제 사용 여부는 §2 스크립트로 확인해야 하며 아직 실행하지 않았다). "REAL 차단"은 LIVE·DYNAMIC(REAL) 신규 생성 거절을 뜻하고, 모의(PAPER·DYNAMIC PAPER)와 기존 세션 조회는 막지 않는다.

| 키 | Visibility | Readiness | 현 사용처(코드) | 12-21 판정 | 2차 삭제 전 확인 조건 |
|---|---|---|---|---|---|
| DAILY_SMA20 | TRADABLE | ENABLED | LIVE 제한 시험(LIMITED_TEST) | 운용 유지(로직 0변경) | 해당 없음 |
| COMPOSITE_MOMENTUM_ICHIMOKU_V2 | TRADABLE | ENABLED | LIVE·DYNAMIC·PAPER·백테스트 | 운용 유지(0변경) | 해당 없음 |
| COMPOSITE_BREAKOUT | TRADABLE | ENABLED | 전 엔진, REGIME_ROUTER 위임 대상 | 운용 유지 | 해당 없음 |
| COMPOSITE_REGIME_ROUTER | TRADABLE | ENABLED | 전 엔진 | 운용 유지 | 해당 없음 |
| COMPOSITE_MTF_BTC | TRADABLE | ENABLED | 전 엔진 | 운용 유지(0변경) | 해당 없음 |
| COMPOSITE_MTF_MOMENTUM | TRADABLE | ENABLED | 전 엔진 | 운용 유지(0변경) | 해당 없음 |
| COMPOSITE_MTF_CONFIRMED | TRADABLE | EXPERIMENTAL | 모의·명시 허용 실전 | 관찰 | 해당 없음 |
| COMPOSITE_MEANREV_BB | TRADABLE | EXPERIMENTAL | 모의·명시 허용 실전 | 관찰 | 해당 없음 |
| COMPOSITE_PULLBACK_MTF | TRADABLE | EXPERIMENTAL | 모의·명시 허용 실전 | 관찰 | 해당 없음 |
| HEIKIN_ASHI_STOCH | TRADABLE | EXPERIMENTAL | 모의·명시 허용 실전 | 관찰 | 해당 없음 |
| H4_TREND_EXPANSION | TRADABLE | BLOCKED | PAPER 전향 모의 전용(H4) | 운용 유지(PAPER), REAL 차단 | 해당 없음(3단계 승인 전 REAL 차단 유지) |
| VWAP | COMPONENT_ONLY | EXPERIMENTAL | 복합 부품 | 부품 유지 | 복합에서 쓰므로 삭제 대상 아님 |
| EMA_CROSS | COMPONENT_ONLY | EXPERIMENTAL | 부품 | 부품 유지 | 복합 참조 0 확인 시에만 검토 |
| BOLLINGER | COMPONENT_ONLY | EXPERIMENTAL | MEANREV_BB 부품 | 부품 유지 | 삭제 대상 아님 |
| GRID | COMPONENT_ONLY | EXPERIMENTAL | MOMENTUM 계열 부품 | 부품 유지 | 삭제 대상 아님 |
| RSI | COMPONENT_ONLY | EXPERIMENTAL | MEANREV_BB 부품 | 부품 유지 | 삭제 대상 아님 |
| MACD | COMPONENT_ONLY | BLOCKED | 복합 부품, 단독 REAL 차단 | 단독 실전 차단 유지 | 부품이므로 삭제 대상 아님 |
| SUPERTREND | COMPONENT_ONLY | EXPERIMENTAL | MTF 상위봉 확인 | 부품 유지 | 삭제 대상 아님 |
| ATR_BREAKOUT | COMPONENT_ONLY | EXPERIMENTAL | BREAKOUT 부품 | 부품 유지 | 삭제 대상 아님 |
| ORDERBOOK_IMBALANCE | COMPONENT_ONLY | EXPERIMENTAL | 부품(WebSocket 필요) | 관찰 | 복합 참조·DB 이력 0 확인 |
| VOLUME_DELTA | COMPONENT_ONLY | EXPERIMENTAL | BREAKOUT 부품 | 부품 유지 | 삭제 대상 아님 |
| H4_SQUEEZE_BREAKOUT | LEGACY_HIDDEN | DEPRECATED | 재현용 보존, REAL 차단 | 폐기 후보 | [1][2][3] 세션 0·보유 0, [4] 최근 로그 없음 |
| COMPOSITE_MOMENTUM | LEGACY_HIDDEN | DEPRECATED | V41 스케줄러·StrategySelector 호환 | 폐기 후보 | DB 0건 + 스케줄러/Selector 참조 제거 경로 |
| COMPOSITE_MOMENTUM_ICHIMOKU | LEGACY_HIDDEN | DEPRECATED | 기존 PAPER RUNNING 호환(문서 기준) | 신규 제외, 보유 인수 대기 | [3] RUNNING 0, 보호 66 포함 여부 |
| COMPOSITE_MTF_MOMENTUM_CLOSED | LEGACY_HIDDEN | DEPRECATED | 수퍼트렌드 검증 팔 A PAPER | 신규 제외, 검증 종료 대기 | [3] RUNNING 0, 보호 66 포함 여부 |
| COMPOSITE_MTF_BTC_STRICT | LEGACY_HIDDEN | DEPRECATED | MTF_BTC와 동작 동일(No-op), 과거 이력 | 폐기 후보 | [2] DYNAMIC RUNNING 0·보유 0(프런트 목업에도 운영 세션으로 존재) |
| TEST_TIMED | LEGACY_HIDDEN | DEPRECATED | 시험 도구(TEST_TOOL) | 시험 도구로 분리 유지 | 수익 전략과 별도. 삭제 여부는 시험 도구 필요성으로 판단 |

## 2. 운영 DB 최소 식별 확인 스크립트

`scripts/ops/check_strategy_usage_readonly.ps1` (UTF-8 BOM, PowerShell 5.1). SSH 1회 임시 스크립트 실행, 단일 `BEGIN TRANSACTION READ ONLY; … ROLLBACK;`, `psql -v ON_ERROR_STOP=1`. 금액·잔고·손익·수익률 컬럼과 보호 #522..587 성과는 조회하지 않는다(보호 여부는 `is_protected_66` 건수만).

실행(운영 읽기 승인 후, 로컬 PowerShell):

```powershell
.\scripts\ops\check_strategy_usage_readonly.ps1 -SavePath docs\evidence\fd17-strategy-review-20261221\usage-readonly.txt
```

판독 기준:

- [1]/[2] LEGACY 키에 `RUNNING` 세션 또는 `open_or_closing_positions > 0`이 있으면 **삭제 불가** — 청산·보호 인수 선행.
- [3] LEGACY 키에 `RUNNING`이 있거나 `is_protected_66 = t` 행이 있으면 구현 삭제 불가(보존 자료 재현성).
- [4a] 최근 시각이 최근 7일 이내면 아직 판단 로그가 쌓이는 것 → 실행 경로 존재. 0건·오래된 시각이면 2차 후보.
- [5] 백테스트 이력은 삭제 근거가 아니라 과거 키 읽기 호환성 유지 대상(행 삭제 금지).
- STOPPED/DELETED 세션만 있으면 구현 삭제는 가능하되 enum/카탈로그 키(과거 조회용)는 유지한다.

검증(로컬): `Parser::ParseFile` 구문 오류 0건, BOM `EFBBBF` 확인. 운영 실행은 하지 않았다.

## 3. 1차 코드 정리·시험 결과

정리(매매 판단 로직 0변경, `StrategyCatalog.java` 메타데이터만):

- DAILY_SMA20 readinessReason의 `LIVE #216` 하드코딩 제거.
- TEST_TIMED `implemented` false→true (API는 이미 `TEST_TOOL`/implemented=true를 내려 메타와 불일치였음). 근거 문구를 시험 도구로 명시.
- TRADABLE 주석 개수 10→11 정정.

차단 경로 점검: `LiveTradingService.createSession`·`DynamicTradingService.createSession(REAL)`은 `StrategyLiveStatusRegistry.isBlocked`(BLOCKED·DEPRECATED)로 거절하고, PAPER는 막지 않는다(기존 계약). 프런트(`types.ts`의 LEGACY 키 타입, `mocks/data.ts`의 STRICT 동적 세션 목업)는 과거 키 표시 호환용이라 수정하지 않았다.

미확정 1건: 프런트 `trading/page.tsx`에 TEST_TIMED LIVE 생성 버튼이 남아 있으나 서버는 DEPRECATED로 거절한다. 시험 도구를 실전 경로에서 쓰려면 별도 결정이 필요해 이번에는 손대지 않았다.

시험(`./gradlew :web-api:test --tests "*Fd17StrategyRetirementGuardTest*" --tests "*StrategyStrictDeprecatedAndListStatusTest*" --tests "*StrategyLiveStatusRegistryTest*" --tests "*StrategyCatalogTest*" --offline`): BUILD SUCCESSFUL — Fd17 11/11, StrictDeprecated 7/7, LiveStatusRegistry 6/6, StrategyCatalogTest 4/4, 실패 0.

## 4. 2차(실제 삭제) 전 운영 DB 핵심 질문

1. LEGACY 6종에 RUNNING 세션이나 OPEN/CLOSING 포지션이 LIVE·DYNAMIC·PAPER 어디에든 남아 있는가?
2. COMPOSITE_MOMENTUM_ICHIMOKU / COMPOSITE_MTF_MOMENTUM_CLOSED / STRICT 세션이 보호 #522..587에 포함되는가(포함 시 구현 보존)?
3. LEGACY 키의 strategy_log 최근 시각이 최근 7일 안인가(아직 실행 경로가 살아 있는가)?
