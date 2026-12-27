# FD14 — 전략 선택형 LIVE(가칭) 사전 설계서 (2026-12-21)

> **문서 성격:** 사전 설계 및 오프라인 Dev 비교 검증(구현·운영 배포·실자금 승인 아님).  
> **선행 조건 준수:** [12월 소액 실전 계획](DECEMBER_SMALL_LIVE_PLAN.md) §3 및 [후속 개발 목록](DEVELOPMENT_BACKLOG.md) FD14에 따라 **12월 말 자료 확보 및 별도 전향 모의 검증 이후**에 구현·착수 여부를 판정한다. 본 설계는 운영 DB·실거래(`#217/#96`)·전향 모의(`#607..637`)·보호 66세션(`#522..587`)을 일절 변경하지 않는다.

---

## 1. 유형 정의 및 기존 엔진과의 경계

| 유형 | 코인 | 전략 | 비고 |
|---|---|---|---|
| **고정코인 LIVE** | 고정 (예: `KRW-BTC`) | 고정 1종 (`DAILY_SMA20`) | 현재 `LIVE #217` 운용 중 |
| **DYNAMIC REAL** | 다수 코인 동적 선정 | 고정 1종 (`CMI_V2`) | 현재 `DYNAMIC #96` 운용 중 |
| **전략 선택형 LIVE (FD14)** | **고정 1코인** | **사전 고정된 국면 규칙에 따라 후보 풀 중 1전략(또는 현금 방어) 선택** | 여러 전략 동시 실행·신호 합산과 엄격히 구분 |

- **금지 원칙:** 과거 구간에서 가장 잘된 전략을 사후에 골라 붙이는(Lookahead/Hindsight) 결과를 선택기 성과로 주장하지 않는다. 모든 국면 분류와 전략 선택은 **시점 `t` 확정 종가(`<= t`)** 로만 결정하고 **익봉(`t+1`) 시가**에서 체결한다.

---

## 2. 핵심 운영 계약 6가지 (FD14 완료 조건 1:1 매핑)

### 2.1 단일 주문/자본 소유자 계약
- 한 코인·한 세션(계좌 내 해당 코인 슬롯)의 동시 보유 포지션은 **최대 1개**로 강제한다.
- 보유 포지션에는 생성 시점의 `ownerStrategy`와 `rulesetHash`를 불변 기록한다.
- 같은 코인에 대해 다른 후보 전략이 동시에 `BUY`를 생성해도 이미 포지션이 존재하면 **중복 매수를 100% 차단**하고 `STRATEGY_CONFLICT_BLOCKED` 사유를 `strategy_log`에 기록한다.

### 2.2 기존 보유 처리 규약 (`HOLD_EXISTING` 채택, `FORCE_ROTATE` 금지)
- 국면이 바뀌어 활성 진입 전략이 변경되더라도 **기존 보유 포지션은 강제 시장가 청산(`FORCE_ROTATE`)하지 않는다.**
- 기존 보유 포지션은 `ownerStrategy`의 정상 청산 신호 또는 세션 손절/익절/비상정지 보호선으로만 종료한다.
- 포지션이 청산되어 무보유 상태가 된 다음 평가 봉부터 새 국면의 전략으로 진입한다.
- **실측 근거 (§4 참조):** Dev 4종목 H4 검증에서 `FORCE_ROTATE`는 강제 교체 228~232회가 발생해 `HOLD_EXISTING` 대비 수익률이 절반 이하(`694.7% → 338.0%`, 10bps)로 급락했다.

### 2.3 판정 불가(`UNSPECIFIED`) 및 방어(`HIGH_VOL_BEAR`) 국면 폴백
- 지표 워밍업 미달, 캔들 결측/지연(`CandleFreshnessGuard`), 거래소 장애(`ExchangeOutageEntryHold`) 등으로 국면이 `UNSPECIFIED`이면 **신규 진입을 100% 차단(`CASH`)** 한다.
- `UNSPECIFIED` 또는 `HIGH_VOL_BEAR` 전환 시 기존 보유 포지션의 손절선을 임의로 급축소하지 않고(§4 실측: 5%→2.5% 축소는 whipsaw로 수익·샤프 악화), 원래 등록된 손절/익절/보호 규칙을 그대로 유지한다.

### 2.4 전환 쿨다운 및 잦은 흔들림(Whipsaw) 억제
- 공격 전략 간 전환(예: `TREND ↔ MR`)에는 최소 쿨다운(`switchCooldownBars`, H4 기준 6봉 = 24시간)을 적용한다.
- 단, 안전 우선 원칙에 따라 **방어/미판정(`HIGH_VOL_BEAR`, `UNSPECIFIED`) 전환은 쿨다운 없이 즉시 신규 진입을 차단**한다.

### 2.5 전환 비용 및 실행 비용 분리 계상
- 전환에 따른 수수료(업비트 KRW 편도 `0.05%`)와 슬리피지(`execution_drift_log` 실측 및 스트레스 `0.10%` / `0.20%`)를 전략별 손익과 분리 기록한다.
- `strategy_log` 및 FD13 `DecisionEvidenceService`에 판단 당시 `regime`, `selectedStrategy`, `ownerStrategy`, `switchCooldownRemaining`을 기록해 사후 감사 가능성을 보장한다.

### 2.6 기존 실거래·보호 세션과의 완전 격리
- 초기 1단계 구현은 반드시 **`PAPER` 전용(`readiness=BLOCKED`)** 으로 격리해 `LIVE`/`DYNAMIC REAL` 생성 경로를 100% 차단한다(Alpha #6 이식 패턴 준용).
- 보호 66세션(`#522..587`), 전향 모의 3트랙(`#607..637`), 실거래(`#217/#96`) 및 공유 자본 풀 한도(`CapitalPoolLimits`, `TrialCostCap`)를 절대 완화하거나 간섭하지 않는다.

---

## 3. 사전 고정 국면 분류 기준 (v1 초안)

시점 `t` 종가 확정 시점의 인과적(`<= t`) 지표만 사용한다:
1. **`UNSPECIFIED`:** `EMA20`, `EMA60`, `EMA180`, `ATR20%` 중 하나라도 미계산/결측/NaN. → **신규 진입 차단(`CASH`)**
2. **`HIGH_VOL_BEAR`:** `close < EMA180` 또는 `ATR20 / close >= 4.5%`. → **신규 진입 차단(`CASH`)**
3. **`TREND_UP`:** `close >= EMA180` 이고 `EMA20 > EMA60` 이며 `(EMA20 - EMA60) / EMA60 >= 0.8%`. → **추세 전략(`TREND`)**
4. **`RANGE_CALM`:** 위 1~3 외(장기 상승 레짐 내 저변동 횡보). → **비추세 전략 또는 현금 방어(`CASH`, §4 비교)**

---

## 4. 오프라인 Dev 구간 정량 비교 실측 (2021-01-01 ~ 2024-12-31, Holdout 봉인)

- **도구:** [simulator.py](../scripts/fd14_selector_study/simulator.py) · [run_dev_study.py](../scripts/fd14_selector_study/run_dev_study.py) · [test_simulator.py](../scripts/fd14_selector_study/test_simulator.py) (`pytest 9/9 PASS`, lookahead-free 불변식 + 장중 손절 동봉 시가 재진입 차단 검증 포함).
- **데이터:** 로컬 `scripts/alpha6_h4_trend/cache/KRW-{BTC,ETH,SOL,XRP}_dev.json.gz` (4시간봉, 외부 네트워크 0회, **2025~2026 Holdout 봉인 미개방**).
- **근거 JSON:** [dev_simulation_results.json](evidence/fd14-selector-design-20261221/dev_simulation_results.json)

### 4.1 기본 비용 시나리오 (편도 수수료 0.05% + 편도 슬리피지 0.10%)

| 정책 | 4종목 평균 누적수익 | 평균 CAGR | 평균 MDD | 2022 평균 MDD | 평균 Sharpe | 총 거래 | 총 실행비용(원) | 강제교체 | 평균 노출 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `BASELINE_BUY_HOLD` | +492.25% | +46.92% | 83.41% | 74.02% | 0.883 | 0 | 5,993 | 0 | 100.0% |
| `BASELINE_SINGLE_TREND` | **+1,245.59%** | **+92.75%** | 39.18% | 30.57% | **1.510** | 311 | 4,177,525 | 0 | 41.8% |
| `BASELINE_SINGLE_MR` | -8.41% | -2.84% | 25.48% | 6.80% | -0.164 | 109 | 302,624 | 0 | 2.2% |
| `SELECTOR_HOLD_EXISTING` | +907.79% | +83.31% | 38.20% | **29.58%** | 1.478 | 227 | 2,883,061 | 0 | 38.3% |
| `SELECTOR_FORCE_ROTATE` | +506.76% | +59.26% | **36.05%** | 31.87% | 1.351 | 337 | 3,136,313 | **248** | 32.2% |
| **`SELECTOR_TREND_OR_CASH`** | +937.11% | +84.00% | 38.25% | 30.76% | 1.482 | **206** | **2,457,733** | 0 | 38.2% |
| `SELECTOR_CONSERVATIVE_FALLBACK` | +845.84% | +80.74% | 38.96% | 30.23% | 1.457 | 231 | 2,831,795 | 0 | 38.1% |

### 4.2 스트레스 비용 시나리오 (편도 수수료 0.05% + 편도 슬리피지 0.20%)

| 정책 | 4종목 평균 누적수익 | 평균 CAGR | 평균 MDD | 2022 평균 MDD | 평균 Sharpe | 총 거래 | 총 실행비용(원) | 강제교체 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `BASELINE_SINGLE_TREND` | +1,037.68% | +84.73% | 40.44% | 32.50% | 1.427 | 312 | 6,278,795 | 0 |
| **`SELECTOR_TREND_OR_CASH`** | +845.49% | +79.26% | **39.07%** | **32.15%** | **1.430** | **206** | **3,870,607** | 0 |
| `SELECTOR_HOLD_EXISTING` | +812.62% | +78.35% | 38.96% | 30.66% | 1.422 | 227 | 4,516,185 | 0 |
| `SELECTOR_CONSERVATIVE_FALLBACK` | +755.06% | +75.78% | 39.74% | 31.41% | 1.400 | 231 | 4,435,241 | 0 |
| `SELECTOR_FORCE_ROTATE` | +413.44% | +52.34% | 38.16% | 33.37% | 1.238 | 337 | 4,711,001 | **244** |

### 4.3 실측에서 도출된 핵심 설계 결론
1. **강제 교체(`FORCE_ROTATE`) 폐기 확정:** 244~248회 강제 교체로 수익률이 `HOLD_EXISTING` 대비 절반 가까이 급감(`907.8% → 506.8%`, 10bps)하며 2022년 MDD도 악화한다.
2. **검증되지 않은 약한 하위 전략 편입 금지:** 단독 기대값이 음수인 평균회귀(`BASELINE_SINGLE_MR`, -8.41%)를 `RANGE_CALM`에 넣으면 `SELECTOR_TREND_OR_CASH`보다 수익·샤프가 모두 떨어진다.
3. **고비용 환경에서의 국면 게이트 효용:** `SELECTOR_TREND_OR_CASH`는 `BASELINE_SINGLE_TREND` 대비 **거래 수 -34%(312→206)·실행 비용 -38%·MDD -1.37%p 개선**을 달성했고, 20bps 스트레스 샤프(`1.430`)에서 단일 추세(`1.427`)를 소폭 상회했다.
4. **방어 국면 손절 급축소(`CONSERVATIVE_FALLBACK`) 비채택:** 손절을 5%→2.5%로 급축소하면 정상 변동에 조기 손절(whipsaw)되어 `HOLD_EXISTING`보다 전 지표가 악화한다.

---

## 5. 2027년 1월 단계별 추진 조건 (착수 게이트)

1. **Gate 0 (12-29~31 완료 후):** 12월 종합 평가([report_december_evaluation_prod.ps1](../scripts/ops/report_december_evaluation_prod.ps1))에서 `LIVE #217`, `DYNAMIC #96`, 전향 모의 3트랙(`H1 A/B`, `Arm C`, `Alpha #6`)의 실측 자료 확보.
2. **Gate 1 (Holdout 사전등록 1회 검증):** 후보 풀을 `TREND`(예: 검증된 `H4_TREND_EXPANSION` 또는 `MTF_BTC`) + `CASH` 또는 별도 Dev 통과 제2전략으로 고정한 뒤, 봉인된 2025~2026 Holdout에서 `BASELINE_SINGLE_TREND` 대비 **비용·MDD·Sharpe 우위**를 1회 검증.
3. **Gate 2 (PAPER 전용 격리 프로토타입):** Holdout 통과 시에만 `PAPER` 전용(`readiness=BLOCKED`)으로 백엔드 프로토타입 이식 + 8~12주 전향 모의 대조(동일 코인 단일전략 vs 선택기).
4. **Gate 3 (소액 실전 별도 승인):** 전향 모의 대조 통과 후 사용자 명시 승인으로 소액 `LIVE` 승격 검토.

## 6. Holdout 1회 개방 판정 결과 (2026-12-28)

- **판정: `PASS_HOLDOUT`** — `SELECTOR_TREND_OR_CASH` 가 `BASELINE_SINGLE_TREND` 대비 §5 Gate 1 핵심 3지표(Sharpe·MDD·실행비용) 우위 및 12/28 실행 추가 보조 조건(평균수익 > 0, 총 거래 ≥ 20)을 10bps·20bps 모두 충족. `simulator.py` 무변경.
- 10bps: 수익 15.84% vs 13.37%, MDD 29.06% vs 32.72%, Sharpe 0.426 vs 0.380, 거래 116 vs 187, 비용 377,361 vs 580,705원.
- 20bps: 수익 9.62% vs 3.65%, MDD 30.65% vs 34.98%, Sharpe 0.323 vs 0.220, 비용 611,811 vs 925,318원.
- 한계: ETH는 후보 열위(MDD 악화), XRP는 후보도 손실, BTC 10bps Sharpe 동률. Gate 2(PAPER 전용, readiness=BLOCKED) 착수 자격만 부여하며 실전·금액 결정은 포함하지 않는다.
- 근거: [fd14-holdout-20261228/README.md](evidence/fd14-holdout-20261228/README.md), [holdout_simulation_results.json](evidence/fd14-holdout-20261228/holdout_simulation_results.json)
