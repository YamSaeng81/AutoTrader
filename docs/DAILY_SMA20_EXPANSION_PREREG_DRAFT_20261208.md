# `DAILY_SMA20` 다중 코인 확장 및 청산 분해 오프라인 백테스트 — 사전 등록 초안 (DRAFT · 2026-12-08)

> **문서 상태:** 📝 **DRAFT (사전 등록 초안 · Claude 교차 검토 및 사용자 FREEZE 확정 전 · 백테스트 미실행)**  
> **범위:** 오프라인 백테스트·분석 전용 (운영 서버 접속·배포·실거래 설정 변경·운영 Java 본체 수정 없음).  
> **선행 근거:** [EXIT_EXPERIMENT_REPORT_20261208.md](EXIT_EXPERIMENT_REPORT_20261208.md) · [EXIT_EXPERIMENT_PREREG_20261208.md](EXIT_EXPERIMENT_PREREG_20261208.md) · [BACKTEST_EXIT_PARITY_CHECK_20261208.md](BACKTEST_EXIT_PARITY_CHECK_20261208.md)

---

## 1. 배경 · 실험 질문 · 표본 오염 명시

### 1-1. 배경
- 직전 청산 구조 비교 실험([EXIT_EXPERIMENT_REPORT_20261208.md](EXIT_EXPERIMENT_REPORT_20261208.md))에서 DYNAMIC 대표 전략 `COMPOSITE_MOMENTUM_ICHIMOKU_V2`(H1)는 대안(`A1`, `A2`) 기각뿐 아니라 현행 기준선 `B0_TP_FIRST`마저 `Panel G` Full `STRESS(0.50%) -34.67%`·Hold-out `-15.29%`로 알파가 입증되지 않았다.
- 반면 기술 보고 전용이었던 트랙 B(`DAILY_SMA20` × `KRW-BTC`)에서는 `B0_L` 대비 `A1_L`(TP 상한 제거·`SignalExitGate` 제거·5% 비상 SL 묶음)이 Full `MAIN +72.50%` / `STRESS +48.79%`(MDD `-37.3~-38.9%`)로 `KRW-BTC B&H`(`+11.23%`, MDD `-66.74%`) 대비 유의미한 후보 신호를 보였다.
- 다만 트랙 B는 ① 단일 코인(`KRW-BTC`)으로 표본 부족(Hold-out 14~19건), ② 3요소 묶음이라 **8% TP 상한 해제 단독 효과**가 분리되지 않았다.

### 1-2. 핵심 질문
1. **(가) 청산 개선 및 인과 분리:** `DAILY_SMA20`에서 현행 고정 8% TP 상한만 제거(`A1_D`)하거나, 추가로 `SignalExitGate` 해제·5% 비상 SL을 결합(`A2_D`)할 때, 비용 차감 후 성과가 현행 LIVE `#203` 기준선(`B0_L_TP_FIRST`) 대비 통계적으로 유의하게 개선되는가?
2. **(나) 다중 코인 일반화 및 절대 수익 후보 자격:** `KRW-BTC` 외 **미열람 코인 패널(`Panel G` 알트 18/21종 및 `Panel M` 비-BTC 3종)**에서도 `DAILY_SMA20`이 왕복 비용 `0.30% · 0.50%`를 견디며 양(+)의 기대값과 안정적 수익 분포를 유지하는가?

### 1-3. 표본 오염 및 해석 한계 (사전 명시)
- **`KRW-BTC` 기열람 표기:** `KRW-BTC` × `DAILY_SMA20` (`B0_L`, `A2_D`)는 [EXIT_EXPERIMENT_REPORT_20261208.md](EXIT_EXPERIMENT_REPORT_20261208.md) §5에서 이미 결과를 열람했으므로 **공식 일반화 검정 패널에서 제외**하고 참고 보고만 한다.
- **생존 편향:** 기존 동결 캐시([ROSTER_FREEZE_SUMMARY.md](../scripts/exit_study/frozen/ROSTER_FREEZE_SUMMARY.md))와 동일하게 상장폐지 종목(`KRW-BLAST` 등)이 제외되어 있어 절대 수익 판정(나)이 상향 편향될 수 있다.
- **운영 구조 차이:** 코인별 독립 백테스트이며, 본 실험 통과가 곧바로 실전 배포·자본 증액 승인을 의미하지 않는다.

---

## 2. 고정 전략 · 비교 팔 (Arms) — 단일 변수 인과 분리

- **대상 전략:** `DAILY_SMA20` ([DailySmaTrendStrategy.java](../strategy-lib/src/main/java/com/cryptoautotrader/strategy/dailysma/DailySmaTrendStrategy.java), H1 입력, UTC `23:00` 일봉 마감 종가 > 최근 20개 닫힌 일봉 SMA → BUY / ≤ SMA → SELL).
- **공통 진입 게이트 (LIVE `#203` 동일):** `Ema200RegimeGate.allowsBuy(window, coin)`(마진 `0%`), `RangeRegimeGate`(raw `MarketRegimeDetector`), `BtcMarketGuard`(평가 시점까지 닫힌 BTC 봉 기준). `BlackSwanGuard` 미포함 명시. `maxHoldHours = 0`(TIME_STOP 없음).

| 팔 | 위치 | 청산 규칙 | 인과 분리 역할 |
|---|---|---|---|
| **`B0_L` (현행 LIVE `#203` 기준선)** | 대조군 | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **고정 TP `8.0%`** · TIME_STOP 없음 · 전략 SELL **ON** (`SignalExitGate`: 180분, `-0.30%~+0.30%`). 동시 터치 **`B0_L_SL_FIRST` · `B0_L_TP_FIRST` 모두 실행** | 현행 기준선 |
| **`A1_D` (TP 상한만 해제)** | **주 대안** | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` 동일 · **TP 상한 없음** · TIME_STOP 없음 · 전략 SELL **ON** (`SignalExitGate` 동일 적용) | **8% TP 캡 제거 단독 효과** 분리 |
| **`A2_D` (순수 일봉 추세 이탈 + 5% 비상 SL)** | 보조 대안 | **비상 SL `5.0%` 고정** · **TP 상한 없음** · TIME_STOP 없음 · 전략 SELL **ON** (**`SignalExitGate` 미적용**) | 직전 트랙 B `A1_L`과 동일(3요소 묶음) |

---

## 3. 데이터 · 패널 · 구간 분할 (기존 동결 데이터 재사용)

- **데이터 출처:** [SHA256SUMS.txt](../scripts/exit_study/frozen/SHA256SUMS.txt) 및 [roster_freeze.json](../scripts/exit_study/frozen/roster_freeze.json) (`SHA-256: 9b9424864e9d589c36a94f87c7b852b312f4de23ef97c086ea8ef9d59c7cfec7`)에 이미 동결된 업비트 H1 캐시를 변경 없이 그대로 재사용한다.
- **패널 구분:**
  1. **공식 판정 패널 — `Panel G` (미열람 알트 · `N_dev = 18`, `N_holdout = 21`):** `DAILY_SMA20`으로 한 번도 실행·열람하지 않은 기존 고정 22종 중 50% 유효봉 통과 종목(`KRW-BLAST` 양 구간 제외, `KRW-JUP/G/INJ` Hold-out만 포함).
  2. **보조 보고 패널 1 — `Panel M_exBTC` (미열람 대형 3종):** `KRW-ETH, KRW-SOL, KRW-XRP` (종목 수 3개로 횡단면 검정력이 제한적이므로 보조 보고 전용).
  3. **참고 보고 — `KRW-BTC` (기열람 1종):** 기존 트랙 B 결과와의 일관성 대조 및 `A1_D`(단독 TP 해제) 분리 확인 전용.
- **구간 분할 (`[start, end)` 반열린 구간, 각 구간 시작 전 500봉 워밍업, 초기자본 리셋):**
  - **Dev:** `[2022-01-01T00:00:00Z, 2026-01-01T00:00:00Z)` (48개월)
  - **Hold-out:** `[2026-01-01T00:00:00Z, 2026-12-07T00:00:00Z)` (11개월, 최종 1회만 실행)

---

## 4. 체결 · 비용 · 회계 통제

- 기존 검증된 격리 Java 하네스([ExitStudyEngine.java](../core-engine/src/test/java/com/cryptoautotrader/core/backtest/exitstudy/ExitStudyEngine.java))의 체결·갭·회계 불변식 규칙을 100% 동일하게 사용한다.
  - 봉 `i` 종가 판정 → 봉 `i+1` 시가 체결, 갭 체결(`min(open, stop)`, `max(open, tp)`), `PERIOD_END` 비용 차감 강제청산.
  - 왕복 비용 2축 독립 재실행: **주 비용 `MAIN 0.30%`** (수수료 `0.05%` + 슬리피지 `0.10%` 편도), **스트레스 비용 `STRESS 0.50%`** (수수료 `0.05%` + 슬리피지 `0.20%` 편도).
  - 초기자본 `10,000,000 KRW/코인`, `investRatio = 0.80`, 동일 초기자본 독립 포트폴리오 합산(일별 가상 리밸런싱 없음).

---

## 5. 성과 지표 · 부트스트랩 · 공식 판정 기준 (`Panel G × MAIN 0.30% × L = 30일`)

- **패널 시간블록 부트스트랩:** 전체 기간(`Dev + Hold-out`, 1,801일)의 일별 평가 수익률 짝차이(`A − B0_L_TP_FIRST`)에 비중첩 공통 시간 블록(`L = 30일` 주 판정, `L = 14/60일` 보조 민감도), `B = 2000`, 고정 시드 `20261209`로 중심화 단측 p값 산출.
- **공식 판정 기준 (트랙 A 사전 등록 §5-3과 동일 구조 유지):**

| 구분 | 통과 조건 (모두 충족 시 통과) | 비고 / 타이브레이커 |
|---|---|---|
| **(가) 개선 가치 (`A` vs `B0_L_TP_FIRST`)** | ① Full `Panel G × 0.30% × L=30`에서 `δ > 0` 및 **Holm-Bonferroni 단측 p값 통과** (`A1_D`·`A2_D` 2개 검정: `p_(1) < 0.025`, `p_(2) < 0.05`)<br>② **Hold-out 점추정**에서 `0.30%`·`0.50%` 모두 `A − B0_L_TP_FIRST > 0`<br>③ Full 동일 비중 포트폴리오 `|MDD(A)| ≤ |MDD(B0_L_TP_FIRST)| × 1.25` | 하나라도 미달 시 `기각/보류`.<br>`A1_D`·`A2_D` 둘 다 (가)·(나) 통과 시 Hold-out `STRESS(0.50%)` **포트폴리오 Calmar가 더 높은 1개** 선정 |
| **(나) 수익 후보 자격 (`A` 단독)** | ① Dev 및 Hold-out 양쪽 모두 `STRESS(0.50%)`에서 **포트폴리오 순수익 > 0** 및 거래당 기대값(`expectancy_entry_pct`) > 0<br>② Hold-out Panel G 완료 왕복 합계 **≥ 50건** (미달 시 `표본 부족` 유보)<br>③ 단일 최고 월 기여 비중(`topMonthConcentrationPct`) **< 80%** | (가) 통과·(나) 미달이면 "덜 잃는 청산일 뿐 수익 전략 아님"으로 결론 |

---

## 6. Claude 교차 검토 요청 포인트 (FREEZE 전 확인)

1. `Panel G`(알트 18/21종)를 `DAILY_SMA20` 공식 일반화 패널로 두고 `Panel M_exBTC`(3종)를 보조 보고로 두는 설계가 타당한지, 아니면 대형주 중심 전략 특성상 `Panel M_exBTC`와 `Panel G`의 역할을 조정해야 하는지.
2. `A1_D`(TP 상한만 해제)와 `A2_D`(TP 해제 + 게이트 해제 + 5% 비상 SL)의 2개 대안 구성이 3요소 묶음의 인과 분리에 충분한지.
3. `DAILY_SMA20`의 Hold-out Panel G 예상 거래 수(약 21종 × 10~20건 ≈ 200~400건)와 `L = 30일`(61블록) 검정력에 블로커가 없는지.
