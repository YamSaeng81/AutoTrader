# FD14 Gate 2 — `SELECTOR_TREND_OR_CASH` PAPER 전용 격리 프로토타입 증적 (2026-12-28)

## 1. 목적 및 착수 근거
- 설계서: [FD14_STRATEGY_SELECTOR_DESIGN_20261221.md](../../FD14_STRATEGY_SELECTOR_DESIGN_20261221.md) §2~§6
- 선행 Gate 1 판정: [fd14-holdout-20261228/README.md](../fd14-holdout-20261228/README.md) — 봉인 Holdout(2025~2026) **`PASS_HOLDOUT`** (10bps +15.84%·Sharpe 0.426·비용 -35%, 20bps +9.62%·Sharpe 0.323·비용 -34%).
- 범위: **Gate 2 `PAPER` 전용 격리 프로토타입(`LiveReadiness.BLOCKED`, `H4` 전용)** 이식. 실자금 `LIVE`·`DYNAMIC REAL` 생성 경로는 `allowExperimentalLive=true`로도 우회할 수 없도록 원천 차단한다.

## 2. 구현 요약 (매매 엔진·DB·실거래 0변경)
| 파일 | 역할 |
|---|---|
| `strategy-lib/.../selector/SelectorTrendOrCashStrategy.java` | `simulator.py`와 1:1 동일한 인과적 EMA20/60/180·ATR20% 시계열 계산, 4국면(`TREND_UP`/`RANGE_CALM`/`HIGH_VOL_BEAR`/`UNSPECIFIED`) 분류, **6봉 전환 쿨다운**(방어 `CASH` 즉시 전환, `CASH→TREND` 6봉 억제, 캔들 시계열 결정론적 재구성으로 재기동 무손실), `HOLD_EXISTING`(강제 교체 금지) 청산 규약 구현 |
| `strategy-lib/.../StrategyRegistry.java` | `SELECTOR_TREND_OR_CASH` 등록 |
| `web-api/.../StrategyCatalog.java` | `TRADABLE`, `implemented=true`, **`LiveReadiness.BLOCKED`**, `H4_ONLY`, 추천 코인 `BTC/ETH/SOL/XRP` 등재 |
| `strategy-lib/.../SelectorTrendOrCashStrategyTest.java` | 국면 분류 경계·`UNSPECIFIED` 차단·`H4` 전용·`HOLD_EXISTING`·6봉 전환 쿨다운 억제/복귀/방어 즉시전환·수식 정합성 11건 검증 |
| `web-api/.../Fd14SelectorPaperIsolationTest.java` | 카탈로그·`StrategyEnablementGate`·`LiveTradingService`/`DynamicTradingService(REAL)` 실자금 생성 차단·`/api/v1/strategies` 메타 검증 4건 |
| `StrategyCatalogTest.java`, `Fd17StrategyRetirementGuardTest.java`, `StrategyLiveStatusRegistryTest.java` | 등록 27종·카탈로그 28키·`BLOCKED` 9종 정합성 갱신 |

## 3. 운영 안전 불변식
- `LiveTradingService`, `DynamicTradingService`, `PaperTradingService` 실행 루프, `core-engine`, Flyway(`V103` 유지), `docker-compose.prod.yml`(`0c098dbe…c5c8`), 보호 66세션(`#522..587`), 전향 모의 3트랙(`#607..637`) **모두 무변경**.
- `SELECTOR_TREND_OR_CASH`는 `LiveReadiness.BLOCKED`로 고정되어 실자금 세션 생성이 원천 거절된다.
- 추후 전향 모의 대조(8~12주, 동일 코인 `BASELINE_SINGLE_TREND` 비교) 시 ETH MDD 악화 및 XRP 손실 여부를 별도 감시 항목으로 추적한다.
