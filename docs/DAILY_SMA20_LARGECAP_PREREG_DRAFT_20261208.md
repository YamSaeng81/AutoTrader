# `DAILY_SMA20 + A1_D` (TP 상한 제거) 미관측 대형 유동성 코인 검증 — 사전 등록 초안 (DRAFT v1 · 2026-12-08)

> **문서 상태:** 📝 **DRAFT v1 (미확정 초안 — Claude 검토 및 사용자 확정 전 데이터 수집·백테스트 실행 금지)**  
> **범위:** 오프라인 백테스트·분석 전용 (운영 서버 접속·배포·실거래 설정 변경·운영 Java 본체 수정 없음).  
> **고정 하네스 기준 커밋:** `ba6deb24` (`ExitStudyEngine.java` 전략 SELL 시가 우선 체결 + 게이트 차단 SL 폴백 포함, JUnit 13/13 통과, 본 실험에서 엔진 코드 수정 0건).  
> **선행 근거:** [DAILY_SMA20_EXPANSION_REPORT_20261208.md](DAILY_SMA20_EXPANSION_REPORT_20261208.md) · [DAILY_SMA20_EXPANSION_PREREG_20261208.md](DAILY_SMA20_EXPANSION_PREREG_20261208.md) · [EXECUTION_COST_FACTCHECK_20261208.md](EXECUTION_COST_FACTCHECK_20261208.md)

---

## 1. 배경 · 단일 실험 가설 · 표본 오염 및 해석 한계

### 1-1. 배경 및 단일 가설
- 직전 다중 코인 확장 실험([DAILY_SMA20_EXPANSION_REPORT_20261208.md](DAILY_SMA20_EXPANSION_REPORT_20261208.md))에서 `DAILY_SMA20`의 일반 알트코인(`Panel G_strict`) 확장은 공식 기각(`REJECT_OR_HOLD_KEEP_CURRENT_203`)되었다.
- 반면 보조 기술 보고에서 **대형 유동성 코인**(`Panel M_exBTC`: `KRW-ETH, KRW-SOL, KRW-XRP` 및 `KRW-BTC`)은 4/4 전 종목에서 방향 일치 개선을 보였고, 3요소 분해 결과 개선 효과의 **98.7%~99.1%**가 오직 **고정 8% TP 상한 제거(`A1_D`)**에서 발생했다(`SL 5%` 고정 및 `SignalExitGate` 제거 기여 ~0).
- 그러나 `Panel M_exBTC`는 **3종 소표본**이자 **사후 관찰된 패턴**이므로, 이를 근거로 운영 `#203` 규칙을 바꾸거나 대형주 확장을 채택할 수 없다.
- **단일 실험 가설:** *"기존 연구에서 단 한 번도 관측하지 않은 업비트 대형 유동성 KRW 코인 패널(`Panel L_unseen_full`)에서도, `DAILY_SMA20`의 고정 8% TP 상한 제거(`A1_D`)가 현행 `#203` 기준선(`B0_L_TP_FIRST`) 대비 유의한 수익 개선과 허용 가능한 낙폭을 재현하는가?"*

### 1-2. 표본 오염 · 편향 및 해석 한계 (사전 명시)
1. **기열람 26종 전면 제외:** 직전 2건의 연구에서 관측한 [roster_freeze.json](../scripts/exit_study/frozen/roster_freeze.json)의 26종(`Panel M` 4종 + `Panel G` 22종)은 공식 패널에서 **100% 제외**한다.
2. **거시 국면 반-오염 Hold-out:** 종목은 완전 미관측이나, 2026년 Hold-out 구간(`[2026-01-01, 2026-12-07)`)의 암호화폐 거시 하락 국면(BTC `-50.5%`) 자체는 이미 알고 있으므로 **거시 반-오염 Hold-out**으로 명시·해석한다.
3. **현재 거래대금 기준 선정의 생존 편향:** 현재 시점(2026-12-08) 업비트 상장 및 최근 30일 거래대금 상위 기준으로 후보를 추출하므로, 2022~2025년 사이 상장폐지·유동성 고갈 종목이 탈락하는 **생존 편향**이 존재한다. 이로 인해 절대 수익 판정(나)은 상향 편향될 수 있으며, **상대 비교(가: `A1_D − B0_L_TP_FIRST`)**를 1차 판단 축으로 삼는다.
4. **검정력 한계 및 기본 결론:** 대형 코인 간 동조성으로 유효 독립 표본 수는 종목 수보다 적다. 직전 실험의 신뢰구간 폭과 동일하게 **통계적 유의성 미달 시 보류(`REJECT_OR_HOLD`)가 기본 결론**이며 사후 기준 완화를 금지한다.

---

## 2. 고정 전략 · 비교 팔 (Arms) — 단일 대안 (`m = 1`)

- **대상 전략 및 공통 게이트:** 직전 확정본([DAILY_SMA20_EXPANSION_PREREG_20261208.md](DAILY_SMA20_EXPANSION_PREREG_20261208.md) §2)과 100% 동일 (`DAILY_SMA20`, H1 입력, `23:00 UTC` 마감 종가 vs 최근 20개 닫힌 일봉 SMA, `Ema200RegimeGate(0%)`, `RangeRegimeGate`, `BtcMarketGuard`, `maxHoldHours = 0`).
- **비교 팔 (다중비교 축소: `m = 1`):**

| 팔 | 위치 | 청산 규칙 | 역할 |
|---|---|---|---|
| **`B0_L_TP_FIRST`** | 공식 대조군 | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **고정 TP `8.0%`** · 전략 SELL ON (`SignalExitGate` ON) | 현행 LIVE `#203` 기준선 (장중 SL/TP 동시 터치 시 보수 대조용 `B0_L_SL_FIRST`도 병행 실행) |
| **`A1_D`** | **유일한 공식 대안 (`m = 1`)** | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **TP 상한 없음** · 전략 SELL ON (`SignalExitGate` ON) | **8% TP 캡 제거 단독 효과** 확증 검정 (`α = 0.05` 단측) |

> `A3_D`, `A2_D`는 직전 3요소 분해에서 추가 기여가 ~0으로 확인되었으므로 다중비교 검정력 희석을 막기 위해 본 확증 실험에서 제외한다.

---

## 3. 미관측 대형 유동성 코인 패널 선정 및 사전 동결 규칙 (Pre-Run Freeze)

가격·수익률·추세 지표를 **일절 보지 않고**, 아래 객관적·기계적 규칙만으로 백테스트 실행 전 패널을 동결한다(`scripts/exit_study/frozen/largecap_roster_freeze.json`).

### 3-1. 후보군 기계적 추출 규칙 (가격/수익률 무관)
1. 업비트 공개 API `GET /v1/market/all?isDetails=true`에서 **`KRW-*` 마켓 전체**를 조회한다.
2. 아래 마켓을 **자동 제외**한다:
   - 기열람 26종 (`roster_freeze.json`의 `panel_m_dev` 4종 + `panel_g_holdout` 21종 + `KRW-BLAST` 1종)
   - 거래유의종목 (`market_warning == "CAUTION"`)
   - 스테이블코인·법정화폐 페그 토큰 (`KRW-USDT`, `KRW-USDC`, `KRW-DAI`, `KRW-TUSD`, `KRW-USDE`, `KRW-FDUSD`, `KRW-PYUSD`, `KRW-XAUT`, `KRW-PAXG` — 자산 특성상 추세 전략 대상 제외)
3. 남은 KRW 마켓 전체에 대해 업비트 공개 API `GET /v1/candles/days?count=30` (기준 종료일: `2026-12-07T00:00:00Z`)의 **30일 누적 거래대금 합계(`sum(candle_acc_trade_price)`) 내림차순**으로 정렬한다.
   - 24시간 거래대금은 하루 단기 펌핑 잡음이 크므로 **30일 누적 거래대금**을 유동성 지표로 고정한다.

### 3-2. 적격 필터 및 패널 동결 (`Panel L_unseen_full`, 목표 `N = 12`종)
30일 거래대금 상위 순위부터 순차적으로 H1 캔들(`[2021-12-01T00:00:00Z, 2026-12-07T00:00:00Z)`)을 수집하고, **백테스트 실행 전** 타임스탬프만으로 아래 3조건을 검사한다:
1. **워밍업:** Dev 시작(`2022-01-01T00:00:00Z`) 이전 유효 H1 봉 ≥ `500`개
2. **봉 충실도:** Dev·Hold-out 각각 `valid_bar_ratio >= 0.50`
3. **B1 마감봉 결측 필터:** Dev·Hold-out 각각 `23:00 UTC` 20일 창 결측 강제 `HOLD` 비율 **`≤ 10.0%`**

- **공식 1차 패널 (`Panel L_unseen_full`):** 위 3조건을 모두 통과하는 30일 거래대금 상위 **`N = 12`종**을 순서대로 채택해 동결한다(후보 30위까지 탐색해도 10종 미만이면 실행 중단 및 사전 등록 재검토).
- **보조 보고 패널 (`Panel L_unseen_recent`):** 30일 거래대금 상위 20위 이내이지만 Dev 상장 이력이 부족해 `Panel L_unseen_full`에서 탈락한 최근 상장 대형주 중, Hold-out 워밍업(≥ 500봉) + Hold-out 결측 HOLD ≤ 10.0%를 통과하는 종목. 통계 검정 없이 **Hold-out 방향 일치율만 보조 보고**한다.
- **무결성 동결:** 수집된 신규 캔들 `.json.gz` 파일 전체의 SHA-256과 30일 거래대금 순위·탈락 사유·결측 HOLD 비율을 `scripts/exit_study/frozen/largecap_roster_freeze.json` 및 `SHA256SUMS_LARGECAP.txt`에 기록·커밋한 뒤 백테스트를 실행한다.

---

## 4. 구간 · 체결 · 비용 · 회계 통제

- **구간 (`[start, end)` 반열린 구간, 구간별 초기자본 리셋):**
  - **Dev:** `[2022-01-01T00:00:00Z, 2026-01-01T00:00:00Z)` (48개월)
  - **Hold-out (거시 반-오염 · 종목 미관측):** `[2026-01-01T00:00:00Z, 2026-12-07T00:00:00Z)` (11개월, **최종 1회만 실행**)
- **하네스:** `ExitStudyEngine.java` (`ba6deb24`, 수정 없음). `BtcMarketGuard`는 기존 동결된 `KRW-BTC.json.gz`(SHA-256 `1158be2c…c3ad15`)을 그대로 참조.
- **비용 2축:** `MAIN 0.30%` (수수료 `0.05%` + 슬리피지 `0.10%` 편도) & `STRESS 0.50%` (수수료 `0.05%` + 슬리피지 `0.20%` 편도).
- **포트폴리오 집계:** 초기자본 `10,000,000 KRW/코인`, `investRatio = 0.80`, 동일 초기자본 독립 계좌 합산.

---

## 5. 성과 지표 · 부트스트랩 · 공식 판정 및 의사결정 매트릭스

- **패널 시간블록 부트스트랩:** Full(`Dev + Hold-out`, 1,801일) `Panel L_unseen_full` 일별 평가 수익률 짝차이(`A1_D − B0_L_TP_FIRST`), 비중첩 공통 시간 블록 `L = 30일`(민감도 `L = 14, 60일`), `B = 2000`, 시드 **`20261210`**, 중심화 단측 p값(`m = 1`).
- **공식 판정 기준 (`Panel L_unseen_full × MAIN 0.30% × L = 30일`):**

| 구분 | 통과 조건 (모두 충족 시 통과) | 비고 |
|---|---|---|
| **(가) 개선 가치 (`A1_D` vs `B0_L_TP_FIRST`)** | ① Full `Panel L_unseen_full × MAIN 0.30% × L=30`에서 `δ > 0` 및 단측 **`p < 0.05`** (`m = 1`)<br>② **Hold-out 점추정**에서 `MAIN 0.30%`·`STRESS 0.50%` 모두 `A1_D − B0_L_TP_FIRST > 0`<br>③ Full 포트폴리오 `|MDD(A1_D)| ≤ |MDD(B0_L_TP_FIRST)| × 1.25`<br>④ **종목별 방향 일치율:** Full `MAIN 0.30%` 기준 `A1_D − B0_L_TP_FIRST > 0`인 종목 비율 **≥ 60%** (이상치 1~2종 견인 착시 차단) | 하나라도 미달 시 **`REJECT_OR_HOLD`** |
| **(나) 수익 후보 자격 (`A1_D` 단독)** | ① Dev·Hold-out 양쪽 모두 `STRESS 0.50%`에서 포트폴리오 순수익 > 0 및 거래당 기대값(`expectancy_entry_pct`) > 0<br>② Hold-out `Panel L_unseen_full` 완료 왕복 합계(`PERIOD_END` 제외) **≥ 30건** (미달 시 `표본 부족` 유보)<br>③ Full · `MAIN 0.30%` 기준 단일 최고 월 기여 비중 **< 80%** | 누적 수익 ≤ 0인 경우 최고 월 기여 비중은 `N/A` |

### 5-1. 의사결정 매트릭스 (사전 고정)

| `Panel L_unseen_full` 공식 판정 | 사전 고정 결론 및 후속 행동 |
|---|---|
| **(가)+(나) 통과** | **대형 유동성 코인 TP 해제 후보 채택(오프라인):** ① `DAILY_SMA20 + A1_D` (TP 상한 제거)의 대형주 횡단면 일반화 근거 확보, ② `#203`(BTC) 및 대형 유동성 코인 대상 **별도 전향 Paper 검증(T0 선언)** 기획 자격 부여 (실전 `#203` 즉시 변경 금지, 별도 운영 승인 필수). |
| **(가) 통과 · (나) 미달** | **TP 8% 캡 열위 확인 · 알트 확장 보류:** 대형 유동성 코인에서 TP 상한 제거의 상대 개선은 확인되나 단독 알트 확장 자격은 미달. `#203`(BTC) 전용 TP 상한 제거 섀도우/Paper 비교 검토로만 범위 제한. |
| **(가) 미달 (`REJECT_OR_HOLD`)** | **기본 결론(`REJECT_OR_HOLD`):** 기존 `Panel M_exBTC`(3종)의 호성적은 소표본 우연으로 판정. `DAILY_SMA20 + A1_D` 규칙 변경·확장 전면 보류 및 현행 `#203` 규칙 유지. 사후 지표 변경·재실행 금지. |

---

## 6. 실행 전 체크리스트 (확정 후 진행 순서)
1. [ ] Claude 사전 등록 초안 v1 검토 (Blocker/Minor 반영)
2. [ ] 사용자 사전 등록 확정 (`DRAFT` → `FREEZE` 커밋)
3. [ ] `scripts/exit_study/collect_largecap_unseen.py` 작성 및 단위 테스트(`pytest`) → 30일 거래대금 순위 스크리닝 + H1 수집 + `largecap_roster_freeze.json` / `SHA256SUMS_LARGECAP.txt` 동결 커밋
4. [ ] `ExitStudyRunner`에서 `Panel L_unseen_full` + `Panel L_unseen_recent` Dev 실행 → Hold-out **단 1회** 실행
5. [ ] `evaluate_largecap.py` 실행 + 최종 보고서 작성 + Claude 교차 검증
