# Next Alpha #6 (`H4_TREND_EXPANSION`) 승격 및 단계적 이식 설계서

- **작성일:** 2026-12-16 KST
- **사전 등록 원본:** `docs/ALPHA6_H4_TREND_EXPANSION_PREREG_20261216.md` (`FREEZE`, 파라미터 사후 튜닝 0건)
- **검증 근거:**
  - 개발 구간(`2021-01-01..2024-12-31`): `docs/evidence/alpha6-h4-dev-20261216.json` → **`PASS_OPEN_HOLDOUT` (7/7 통과)**
  - 봉인 홀드아웃(`2025-01-01..2026-12-15`, 단 1회 개방): `docs/evidence/alpha6-h4-holdout-20261216.json` → **`PASS_HOLDOUT` (6/6 통과)**
  - 리스크·비용 민감도 프로파일: `docs/evidence/alpha6-h4-risk-dev-20261216.json`, `docs/evidence/alpha6-h4-risk-holdout-20261216.json`

---

## 1. 오프라인 검증 요약 (Alpha #1~#7 비교)

| 후보 | 축 / 타임프레임 | Dev 결과 | Holdout 결과 | 판정 |
|---|---|---|---|---|
| Alpha #1 | 펀딩·베이시스 24h | PF 1.01 | 봉인 | `DROP_DEV` |
| Alpha #2 | KRW-BTC 할인 | 2거래 | 봉인 | `DROP_DEV` |
| Alpha #3 | D1 Donchian 20/10 | PF 3.56, 2022 MDD 20.79% (>20%) | 봉인 | `DROP_DEV` |
| Alpha #4 | D1 TSMOM + BTC SMA200 | 샤프 1.52, 2022 MDD 1.91% (7/7) | -2.37%, 샤프 -0.03 | `DROP_HOLDOUT` |
| Alpha #5 | D1 급락 반전 | PF 0.69, -14.67% | 봉인 | `DROP_DEV` |
| **Alpha #6** | **H4 변동성 확장 추세 돌파** | **+472.8%, 샤프 2.22, MDD 11.1%, 2022 MDD 11.0%, PF 5.80 (7/7)** | **+33.8%, 샤프 1.04, MDD 14.5%, 64거래, PF 1.86 (6/6)** | **`PASS_HOLDOUT`** |
| Alpha #7 | H4 교차 상대강도 로테이션 | +522.9%, 샤프 2.13, 2022 MDD 16.41% (>15%) | 봉인 | `DROP_DEV` |

### Alpha #6 홀드아웃 세부 강건성
- **종목별 분산 (전 종목 PF > 1.50):**
  - `KRW-BTC`: 18거래, Net PF `1.65`
  - `KRW-ETH`: 17거래, Net PF `1.53`
  - `KRW-SOL`: 15거래, Net PF `1.92`
  - `KRW-XRP`: 14거래, Net PF `2.43`
  - 최고 종목(`KRW-XRP`) 제외 시에도 3종목 합계 Net PnL `+0.203`, **Net PF `1.68`**.
- **연도별 분산:** 2025년 `+22.02%` (샤프 `1.39`, MDD `9.34%`, PF `2.17`), 2026년 `+9.62%` (샤프 `0.68`, MDD `13.12%`, PF `1.57`).
- **비용 민감도 (Holdout):**
  - 편도 `0.05%`: `+37.47%` (샤프 `1.13`, PF `1.99`)
  - 편도 `0.15%`(기본): `+33.76%` (샤프 `1.04`, PF `1.86`)
  - 편도 `0.25%`(스트레스): `+30.15%` (샤프 `0.95`, PF `1.74`)
  - 편도 `0.50%`(왕복 1.00% 극단): `+21.55%` (샤프 `0.72`, PF `1.49`, MDD `18.92%`)
- **운용 시 주의해야 할 리스크 프로파일:**
  - **최장 언더워터 기간:** Holdout `395일` (Dev `241일`), 월간 양수 비율 Holdout `29.2%` (Dev `56.3%`).
  - 추세 추종의 전형적 특성상 횡보·하락 구간에서는 장기간 현금(평균 동시 보유 `0.57`종목) 또는 소폭 손절로 대기하다가 소수의 강한 확장 추세에서 수익을 회수한다. 조기 심리 중단(중도 전략 변경)을 방지하기 위해 최소 **6개월 이상** 전향 모의 관찰 기간을 사전 고정해야 한다.

---

## 2. 코드베이스 아키텍처 감사 결과 및 핵심 제약

기존 코드베이스 감사(`TimeFrame`, `UpbitCandleCollector`, `MarketDataSyncService`, `CandleFreshnessGuard`, `PaperTradingService`, `LiveTradingService`, `StrategyCatalog`) 결과:

1. **이미 준비된 인프라:**
   - H4(240분봉) 수집·저장·닫힌 봉 판정·최신성 검사는 `timeframe` 일반화로 이미 동작한다.
   - `MarketDataSyncService` 기본 동기화 520봉은 Alpha #6 워밍업 요구치(185봉)를 충분히 충족한다.
2. **이식 시 반드시 해결해야 할 3가지 갭:**
   - **갭 A (교차 BTC H4 입력 및 EMA180 워밍업 창):** `MarketDataSyncService`는 현재 활성 세션의 코인만 520봉 동기화한다. 520봉 창에서는 EMA180 시드 잔존 가중치가 약 `2.3%` 남아 장기 누적 EMA와 미세 괴리가 생기므로, 2단계 이식 시 **`KRW-BTC` 포함 4종목 H4 캔들을 최소 900봉(`H4TrendExpansionStrategy.RECOMMENDED_EMA_WARMUP_BARS`, 시드 잔존 가중치 `< 0.05%`) 이상** 조회·전달하도록 고정한다.
   - **갭 B (포지션 최고 종가 상태):** `PaperPositionEntity`에는 진입 후 최고 종가 컬럼이 없다. Flyway 스키마 변경 없이 **`entryBarTime`(신호 봉이 아닌 진입 체결 봉 시작 시각) 이후 닫힌 H4 봉의 종가 최댓값**을 `reconstructHighestClose()`로 결정론적 재계산하면 서버 재기동 시에도 상태 유실이 0건이다.
   - **갭 C (엔진 공통 청산 게이트 충돌 — 최대 리스크):** 기존 `PaperTradingService` / `LiveTradingService`의 고정 SL/TP, `SignalExitGate` 본전 청산 차단(`±0.30%`), `RangeRegimeGate`, 시간 초과 강제 청산이 개입하면 Alpha #6의 고유 청산 규칙(`LL24` + `Chandelier 3.5*ATR24`, 진입 당봉 청산 금지)과 괴리가 발생한다.

---

## 3. 단계별 안전 이식 계획 (운영 세션 영향 0 원칙)

현재 운영 중인 `LIVE #216`, `DYNAMIC #95`, 전향 A/B/C(`#607..633`), 보호 66세션(`PAPER #522..587`)에 일절 간섭하지 않도록 3단계로 분리한다.

### 1단계 — `strategy-lib` 순수 전략 모듈 구현 및 Python↔Java 1:1 Parity 검증 (금일 완료 목표)
- `strategy-lib/src/main/java/com/cryptoautotrader/strategy/h4trend/H4TrendExpansionStrategy.java` 신규 구현:
  - 지표(`EMA180`, `HH48_prev`, `LL24_prev`, `ATR12/24/72`), 진입 판정, 변동성 목표 비중(`min(0.008 / max(atr24/close*sqrt(6), 0.01), 0.25)`), `LL24` + `Chandelier 3.5*ATR24` 청산, 진입 당봉 청산 금지.
  - `StrategyRegistry` / `StrategyCatalog` 전역 등록은 2단계로 보류하여 기존 카탈로그(26종)·지문 테스트·운영 생성 경로 영향 **0건** 유지.
- `H4TrendExpansionStrategyTest` 작성:
  - Python `evaluate_alpha6_h4.py`와 동일 합성/실제 경계 입력에서 지표·비중·진입/청산 신호가 오차 `1e-9` 이내로 100% 일치함을 JUnit으로 고정.

### 2단계 — `PAPER` 전용 전향 모의 경로 연결 (별도 PR / 승인 후)
- `StrategyCatalog`에 `H4_TREND_EXPANSION` 등록 시 `readiness = BLOCKED` (실자금 LIVE/DYNAMIC `allowExperimentalLive=true`로도 100% 차단), `allowedTimeframes = ["H4"]`. Flyway 스키마 변경 0건.
- 단일 술어 `isH4Trend(session)`로 기존 세션(`H1`/`M15`/`DAILY_SMA20`/`#522..587`/`#607..633`) 경로에 0영향 격리 분기:
  - `MarketDataSyncService.collectionTargets` (`:101-109`): `H4_TREND_EXPANSION` 활성 시 `KRW-BTC` H4 동기화 자동 포함 및 `SYNC_CANDLE_COUNT` (`:51`) H4 한정 900봉.
  - `PaperTradingService.fetchRecentCandles` (`:2338`): H4 한정 900봉 조회, 평가 `params` (`:1004-1017`)에 `btcCandles`/`inPosition`/`entryBarTime` 주입.
  - 진입 게이트 우회: `RangeRegimeGate` (`:1030`), `EntryFilter` (`:1055`).
  - 캔들·실시간 청산 우회: 트레일링·고정 SL/TP (`:1105-1120`), 시간초과 (`:1145`), `SignalExitGate` (`:1227-1240`), `alignedPriceExits` (`:1359,:1371`), `alignedExitsWithoutCandles` (`:1573,:1584`) → 전략 자체 `LL24`/`Chandelier` 청산 전담.
  - 사이징(`executeBuy`, `:1965-2030`): `computeTargetWeight(close, atr24)` 연계 및 4종목 공유 자본 vs 세션별 독립 자본 근사 차이를 전향 계획서에 명시.
- `crypto-trader-frontend` `StrategyType` 및 `/paper-trading` 타임프레임 옵션(`H4`) 추가 + 8개 회귀 테스트(기존 26종·보호 66세션 무영향, LIVE/DYNAMIC 차단, H4 진입/당봉금지/재기동 복원) 작성.
- 4종목(`BTC/ETH/SOL/XRP`) 전향 모의 세션 사전 등록 및 최소 90~180일 실시간 축적.

### 3단계 — 제한 실거래 승격 검토 (전향 모의 종료 후 별도 사용자 승인)
- 전향 모의 체결가 vs 오프라인 H4 시가 체결 슬리피지 괴리, 실제 가용 KRW 4종목 동시 배분, 비상 정지·잔고 대조(FD06) 정합성 확인 후 별도 계획 승인 시에만 실자금 투입 검토.
