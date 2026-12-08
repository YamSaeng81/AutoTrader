# `DAILY_SMA20` 다중 코인 확장 및 청산 분해 오프라인 백테스트 — 사전 등록 확정본 (FREEZE · 2026-12-08)

> **문서 상태:** 🔒 **FREEZE (사전 등록 확정 · 2026-12-08 15:01 KST 사용자 확정 · Claude Blocker B1~B5 및 Minor 1~7 반영 완료 · 백테스트 실행 전 동결)**  
> **범위:** 오프라인 백테스트·분석 전용 (운영 서버 접속·배포·실거래 설정 변경·운영 Java 본체 수정 없음).  
> **고정 하네스 기준 커밋 (B2 반영):** `28da48a8` (`ExitStudyEngine.java` 전략 SELL 시가 우선 체결 교정 + 회귀 단위 테스트 #11 통과).  
> **선행 근거:** [EXIT_EXPERIMENT_REPORT_20261208.md](EXIT_EXPERIMENT_REPORT_20261208.md) · [EXIT_EXPERIMENT_PREREG_20261208.md](EXIT_EXPERIMENT_PREREG_20261208.md) · [EXECUTION_COST_FACTCHECK_20261208.md](EXECUTION_COST_FACTCHECK_20261208.md)

---

## 1. 배경 · 실험 질문 · 표본 오염 및 해석 한계

### 1-1. 배경
- 직전 청산 구조 비교 실험([EXIT_EXPERIMENT_REPORT_20261208.md](EXIT_EXPERIMENT_REPORT_20261208.md))에서 `COMPOSITE_MOMENTUM_ICHIMOKU_V2`(H1)는 대안(`A1`, `A2`) 기각뿐 아니라 현행 기준선 `B0_TP_FIRST`마저 알파가 입증되지 않았다.
- 반면 기술 보고 전용 트랙 B(`DAILY_SMA20` × `KRW-BTC`)에서는 `A1_L`(TP 상한 제거·`SignalExitGate` 제거·5% 비상 SL 묶음)이 Full `MAIN +72.50%` / `STRESS +48.79%`(MDD `-37.3~-38.9%`)로 후보 신호를 보였다.
- 본 실험은 ① `TP 상한 해제`, `SL 5% 고정`, `SignalExitGate 제거` 3요소를 **2×2 단계적으로 인과 분리**하고, ② `KRW-BTC` 외 **알트 패널(`Panel G`) 및 대형 3종(`Panel M_exBTC`)**에서 `DAILY_SMA20`의 일반화·수익 후보 자격을 검증한다.

### 1-2. 표본 오염 및 해석 한계 (사전 명시 — Minor 2 · B4)
1. **`KRW-BTC` 기열람 제외:** `KRW-BTC` × `DAILY_SMA20` (`B0_L`, `A2_D`)는 직전 보고서 §5에서 이미 결과를 열람했으므로 **공식 일반화 검정에서 제외**하고 참고 보고만 한다.
2. **반-오염 Hold-out (Semi-Contaminated Hold-out, Minor 2):** 2026년 Hold-out 구간(`[2026-01-01, 2026-12-07)`)은 전략은 다르나 동일 코인·동일 기간의 하락 국면(BTC `-50.5%`)을 직전 `CMI_V2` 실험에서 이미 열람했다. 따라서 본 실험의 Hold-out은 완전 미열람 표본이 아닌 **반-오염 Hold-out**으로 명시·해석한다.
3. **생존 편향:** 동결 캐시([ROSTER_FREEZE_SUMMARY.md](../scripts/exit_study/frozen/ROSTER_FREEZE_SUMMARY.md))에서 상장폐지 종목(`KRW-BLAST` 등)이 제외되어 절대 수익 판정(나)이 상향 편향될 수 있다.
4. **검정력 한계 및 기본 결론 (B4):** `DAILY_SMA20`은 시장 노출 비중이 약 50%로 `CMI_V2`(8~27%)보다 변동 분산이 크고, 알트코인 간 강한 동조성으로 인해 18~21종이라도 유효 독립 표본 수는 훨씬 적다. 직전 부트스트랩 95% 신뢰구간 폭(약 66~118%p) 기준, **최소 검출 효과(MDE)는 대략 `+50%p` 이상**으로 예상된다. 따라서 **통계적 유의성 미달 시 보류(`REJECT_OR_HOLD`)가 기본 결과**임을 사전에 고정하며, 사후에 기준을 완화하지 않는다.

---

## 2. 고정 전략 · 비교 팔 (Arms) — 3요소 단계적 인과 분리 (B3 반영)

- **대상 전략:** `DAILY_SMA20` ([DailySmaTrendStrategy.java](../strategy-lib/src/main/java/com/cryptoautotrader/strategy/dailysma/DailySmaTrendStrategy.java), H1 입력, UTC `23:00` 일봉 마감 종가 > 최근 20개 닫힌 일봉 SMA → BUY / ≤ SMA → SELL).
- **운영 동일 결측 동작 (B1):** `DailySmaTrendStrategy`는 최근 20일 창 중 하루라도 `23:00 UTC` 마감 봉이 누락되면 `HOLD`를 반환한다(BUY·SELL 모두 미발생). 운영 전략 코드 수정 없이 동일 동작을 유지하되, 아래 §3-2의 사전 결측 HOLD 필터를 적용한다.
- **게이트 차단·재진입 시점 (Minor 4):** 신호가 `23:00 UTC` 일봉 마감 봉에서만 생성되므로, `SignalExitGate`에 차단된 `SELL`은 **24시간 뒤 다음 일봉 마감**에서 재평가된다. `SL/TP` 청산 후 재진입도 다음 `23:00 UTC` 일봉 마감에서만 가능하다.
- **공통 진입 게이트 (LIVE `#203` 동일):** `Ema200RegimeGate.allowsBuy(window, coin)`(마진 `0%`), `RangeRegimeGate`, `BtcMarketGuard`(닫힌 BTC 봉 기준). `BlackSwanGuard` 미포함. `maxHoldHours = 0`(TIME_STOP 없음).

| 팔 | 위치 | 청산 규칙 | 단계적 인과 분리 역할 |
|---|---|---|---|
| **`B0_L` (현행 LIVE `#203` 기준선)** | 대조군 | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **고정 TP `8.0%`** · 전략 SELL ON (`SignalExitGate` ON). **`B0_L_SL_FIRST` · `B0_L_TP_FIRST` 모두 실행**, 공식 판정은 **`B0_L_TP_FIRST`** (Minor 3) | 현행 기준선 |
| **`A1_D` (TP 상한만 해제)** | 대안 1 | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **TP 상한 없음** · 전략 SELL ON (`SignalExitGate` ON) | `A1_D − B0_L` = **8% TP 캡 제거 단독 효과** |
| **`A3_D` (TP 해제 + 5% 고정 SL)** | 대안 2 | **비상 SL `5.0%` 고정** · **TP 상한 없음** · 전략 SELL ON (`SignalExitGate` ON) | `A3_D − A1_D` = **SL 5% 고정 전환 단독 효과** (기술 보고) |
| **`A2_D` (TP 해제 + 5% SL + 게이트 OFF)** | 대안 3 | **비상 SL `5.0%` 고정** · **TP 상한 없음** · 전략 SELL ON (**`SignalExitGate` OFF**) | `A2_D − A3_D` = **게이트 제거 단독 효과** (기술 보고), 직전 트랙 B `A1_L`과 동일 |

- **공식 다중비교 (`m = 3`):** `A1_D`, `A3_D`, `A2_D` 각각을 기준선 `B0_L_TP_FIRST`와 비교한다(Holm-Bonferroni 3개 검정: `0.05/3 ≈ 0.0167`, `0.025`, `0.05`). 팔 간 차분(`A3_D − A1_D`, `A2_D − A3_D`)은 공식 판정이 아닌 기술적 요인 분해 보고 전용이다.

---

## 3. 데이터 · 패널 · 마감봉 결측 사전 필터 (B1 · Minor 1 반영)

### 3-1. 데이터 및 구간 분할
- **원본 캐시 재사용:** [SHA256SUMS.txt](../scripts/exit_study/frozen/SHA256SUMS.txt) 및 [roster_freeze.json](../scripts/exit_study/frozen/roster_freeze.json) (`SHA-256: 9b9424864e9d589c36a94f87c7b852b312f4de23ef97c086ea8ef9d59c7cfec7`)에 동결된 업비트 H1 캐시를 변경 없이 재사용한다.
- **구간 (`[start, end)` 반열린 구간, 500봉 워밍업, 구간별 초기자본 리셋):**
  - **Dev:** `[2022-01-01T00:00:00Z, 2026-01-01T00:00:00Z)` (48개월)
  - **Hold-out (반-오염):** `[2026-01-01T00:00:00Z, 2026-12-07T00:00:00Z)` (11개월, **최종 1회만 실행**)

### 3-2. `23:00 UTC` 일봉 마감 결측 HOLD 사전 필터 (B1 — 백테스트 실행 전 동결)
- 백테스트 실행 **전**에 캔들 타임스탬프만 읽어 각 코인의 `23:00 UTC` 마감봉 존재 여부 및 **최근 20일 창 결측으로 `DailySmaTrendStrategy`가 강제 `HOLD`되는 일수·비율**을 구간별(Dev / Hold-out)로 산출해 `scripts/exit_study/frozen/daily_sma_roster_freeze.json`으로 동결한다.
- **사전 제외 기준:** 해당 구간에서 `23:00 UTC` 20일 창 결측으로 강제 `HOLD`되는 일수 비율이 **10.0%를 초과하는 코인은 공식 `Panel G`에서 제외**한다(제외 코인 목록과 결측 HOLD 비율을 전수 보고).
- **참고 확인:** 제외된 코인을 포함한 전체 로스터 결과도 보조 민감도로 함께 기록한다.

### 3-3. 패널 역할 고정 (Minor 1)
1. **공식 판정 패널 — `Panel G_strict` (결측 HOLD ≤ 10% 통과 미열람 알트):** Dev/Hold-out 각각의 사전 동결 통과 로스터.
2. **보조 보고 1 — `Panel M_exBTC` (미열람 대형 3종: `KRW-ETH, KRW-SOL, KRW-XRP`):** 통계 검정은 수행하지 않으며, **방향 일치 여부(`A − B0_L_TP_FIRST > 0`인 종목 수 / 3)** 및 수익·MDD 요약만 보고한다.
3. **참고 보고 2 — `KRW-BTC` (기열람 1종):** 교정된 하네스(`28da48a8`) 기준 `B0_L`, `A1_D`, `A3_D`, `A2_D` 재계산 및 기존 트랙 B와의 대조 전용.

---

## 4. 체결 · 비용 · 회계 통제 (B2 · Minor 7 반영)

- **교정된 격리 Java 하네스 (`28da48a8` 이후):**
  - 봉 `i` 종가 `SELL`(게이트 통과) → 봉 `i+1` 시가 체결을 **봉 `i+1` 장중 SL/TP 터치 검사보다 시간상 먼저** 실행한다(B2/M11 교정).
  - 갭 체결(`min(open, stop)`, `max(open, tp)`), `PERIOD_END` 비용 차감 강제청산, 회계 불변식(허용오차 1원).
- **왕복 비용 2축 (Minor 7):** [EXECUTION_COST_FACTCHECK_20261208.md](EXECUTION_COST_FACTCHECK_20261208.md) 기준 **주 비용 `MAIN 0.30%`** (수수료 `0.05%` + 슬리피지 `0.10%` 편도) 및 알트 호가·체결 깊이 열위를 반영한 **스트레스 비용 `STRESS 0.50%`** (수수료 `0.05%` + 슬리피지 `0.20%` 편도)를 독립 재실행하며, 판정 조건 (가)-②·(나)-①에 `STRESS 0.50%`를 필수 반영한다.
- **포트폴리오 집계:** 초기자본 `10,000,000 KRW/코인`, `investRatio = 0.80`, 동일 초기자본 독립 계좌 합산(일별 가상 리밸런싱 없음).

---

## 5. 성과 지표 · 부트스트랩 · 공식 판정 및 의사결정 매트릭스 (B5 · Minor 5~6 반영)

- **패널 시간블록 부트스트랩:** 전체 기간(`Dev + Hold-out`, 1,801일) 일별 평가 수익률 짝차이(`A − B0_L_TP_FIRST`)에 비중첩 공통 시간 블록(`L = 30일` 주 판정, `L = 14/60일` 민감도), `B = 2000`, 시드 **`20261209`** (직전 `CMI_V2` 실험 시드 `20261208`과 독립된 신규 실험 식별 시드, Minor 5)로 중심화 단측 p값 산출.
- **공식 판정 기준 (`Panel G_strict × MAIN 0.30% × L = 30일`):**

| 구분 | 통과 조건 (모두 충족 시 통과) | 세부 정의 (Minor 6) |
|---|---|---|
| **(가) 개선 가치 (`A` vs `B0_L_TP_FIRST`)** | ① Full `Panel G_strict × 0.30% × L=30`에서 `δ > 0` 및 **Holm-Bonferroni 단측 p값 통과** (`m = 3`: `p_(1) < 0.0167`, `p_(2) < 0.025`, `p_(3) < 0.05`)<br>② **Hold-out 점추정**에서 `0.30%`·`0.50%` 모두 `A − B0_L_TP_FIRST > 0`<br>③ Full 동일 비중 포트폴리오 `|MDD(A)| ≤ |MDD(B0_L_TP_FIRST)| × 1.25` | 하나라도 미달 시 **`REJECT_OR_HOLD`**.<br>복수 팔이 (가)+(나) 통과 시 Hold-out `STRESS(0.50%)` **포트폴리오 Calmar가 가장 높은 1개** 선정 |
| **(나) 수익 후보 자격 (`A` 단독)** | ① Dev·Hold-out 양쪽 모두 `STRESS(0.50%)`에서 **포트폴리오 순수익 > 0** 및 거래당 기대값(`expectancy_entry_pct`) > 0<br>② Hold-out `Panel G_strict` **완료 왕복 합계(`PERIOD_END` 제외) ≥ 50건** (미달 시 `표본 부족` 유보)<br>③ Full · `MAIN 0.30%` 기준 단일 최고 월 기여 비중(`topMonthConcentrationPct`) **< 80%** | 누적 수익 ≤ 0인 경우 최고 월 기여 비중은 **`N/A`**로 표기(판정 (나)-①에서 이미 미달) |

### 5-1. 실험 결과별 의사결정 매트릭스 (B5 사전 고정)

| `Panel G_strict` 공식 판정 | 참고 패널 (`Panel M_exBTC` 방향 일치 & `KRW-BTC`) | 사전 고정 결론 및 후속 행동 |
|---|---|---|
| **(가)+(나) 통과** | `M_exBTC` ≥ 2/3 양수 & BTC 개선 유지 | **일반화 후보 채택(오프라인):** ① LIVE `#203`(BTC) 청산 규칙 변경(TP 해제 등) 제안의 횡단면 근거 확보, ② 알트 확장 후보로 별도 전향 Paper 검증 기획(실전 배포·자본 증액은 별도 운영 승인 절차 필수). |
| **(가)+(나) 통과** | `M_exBTC` < 2/3 또는 BTC 악화 | **알트 전용 후보로 한정:** LIVE `#203`(BTC) 청산 규칙은 변경하지 않고, 알트 전용 Paper 검증 후보로만 분리 검토. |
| **(가) 통과 · (나) 미달** | 무관 | **방어적 청산 개선 확인, 알트 확장 보류:** `DAILY_SMA20` 알트 확장은 기각. BTC `#203` 변경은 단독 근거 불충분으로 현행 유지 또는 별도 BTC 전용 검토. |
| **(가) 미달 (`REJECT_OR_HOLD`)** | `M_exBTC`/BTC 개선 여부 무관 | **기본 결론(`REJECT_OR_HOLD`):** 현행 LIVE `#203` 규칙 유지 및 알트 확장 기각. 사후 지표 변경·재실행 금지. |
