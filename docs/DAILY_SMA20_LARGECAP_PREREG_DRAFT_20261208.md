# `DAILY_SMA20 + A1_D` (TP 상한 제거) 미관측 대형 유동성 코인 검증 — 사전 등록 초안 (DRAFT v2 · 2026-12-08)

> **문서 상태:** 🔒 **확정 이관 완료 — 공식 확정본은 [DAILY_SMA20_LARGECAP_PREREG_20261208.md](DAILY_SMA20_LARGECAP_PREREG_20261208.md) 참조.**  
> **범위:** 오프라인 백테스트·분석 전용 (운영 서버 접속·배포·실거래 설정 변경·운영 Java 본체 및 하네스 본문 수정 0건).  
> **고정 하네스 기준 커밋:** `ba6deb24` (`ExitStudyEngine.java` 전략 SELL 시가 우선 체결 + 게이트 차단 SL 폴백 포함, JUnit 13/13 통과, 본 실험에서 Java 코드 수정 0건).  
> **선행 근거:** [DAILY_SMA20_EXPANSION_REPORT_20261208.md](DAILY_SMA20_EXPANSION_REPORT_20261208.md) · [DAILY_SMA20_EXPANSION_PREREG_20261208.md](DAILY_SMA20_EXPANSION_PREREG_20261208.md) · [EXECUTION_COST_FACTCHECK_20261208.md](EXECUTION_COST_FACTCHECK_20261208.md)

---

## 1. 배경 · 단일 실험 가설 · 표본 오염 및 해석 한계

### 1-1. 배경 및 단일 가설
- 직전 다중 코인 확장 실험([DAILY_SMA20_EXPANSION_REPORT_20261208.md](DAILY_SMA20_EXPANSION_REPORT_20261208.md))에서 `DAILY_SMA20`의 일반 알트코인(`Panel G_strict`) 확장은 공식 기각(`REJECT_OR_HOLD_KEEP_CURRENT_203`)되었다.
- 반면 보조 기술 보고에서 **대형 유동성 코인**(`Panel M_exBTC`: `KRW-ETH, KRW-SOL, KRW-XRP` 및 `KRW-BTC`)은 4/4 전 종목에서 방향 일치 개선을 보였고, 3요소 분해 결과 개선 효과의 **98.7%~99.1%**가 오직 **고정 8% TP 상한 제거(`A1_D`)**에서 발생했다(`SL 5%` 고정 및 `SignalExitGate` 제거 기여 ~0).
- 그러나 `Panel M_exBTC`는 **3종 소표본**이자 **사후 관찰된 패턴**이므로, 이를 근거로 운영 `#203` 규칙을 바꾸거나 대형주 확장을 채택할 수 없다.
- **단일 실험 가설 (Minor 1 반영):** *"직전 연구에서 **`DAILY_SMA20` 및 `A1_D` 전략 결과를 관측한 적 없는** 업비트 대형 유동성 KRW 코인 패널(`Panel L_unseen_full`)에서도, `DAILY_SMA20`의 고정 8% TP 상한 제거(`A1_D`)가 현행 `#203` 기준선(`B0_L_TP_FIRST`) 대비 유의한 수익 개선과 허용 가능한 낙폭을 재현하는가?"*

### 1-2. 표본 오염 · 편향 및 해석 한계 (사전 명시 — B1 · Minor 1 반영)
1. **기열람 26종 전면 제외:** 직전 2건의 연구에서 관측한 [roster_freeze.json](../scripts/exit_study/frozen/roster_freeze.json)의 26종(`Panel M` 4종 + `Panel G` 21종 + `KRW-BLAST` 1종)은 공식 패널에서 **100% 제외**한다. 일부 대형주(예: `ADA`, `AVAX`, `DOGE`, `LINK`, `SUI` 등)는 과거 타 전략(`SUPERTREND` 등) 모의 기록에 등장한 이력이 있으나, **`DAILY_SMA20` 및 `A1_D` 결과는 단 한 번도 관측하지 않았음**을 범위로 한정한다.
2. **거시 국면 반-오염 Hold-out:** 종목별 `DAILY_SMA20` 결과는 미관측이나, 2026년 Hold-out 구간(`[2026-01-01, 2026-12-07)`)의 거시 하락 국면(BTC `-50.5%`) 자체는 이미 알고 있으므로 **거시 반-오염 Hold-out**으로 명시·해석한다.
3. **거래대금 시점 분리(B1 해소) 및 잔존 생존 편향:**
   - 결과(큰 추세 발생 여부)와 거래대금 순위 간의 Look-ahead 편향을 차단하기 위해, `Panel L_unseen_full`의 유동성 순위는 Hold-out 끝(2026-12)이 아닌 **Dev 시작 직전 시점(`to=2021-12-01T00:00:00Z`, 30일 누적 거래대금)**으로 매긴다.
   - 다만 2026-12-08 현재 업비트에 상장 유지 중인 마켓 목록(`/v1/market/all`)에서 출발하므로 2022~2026년 사이 상장폐지된 종목이 빠지는 **생존 편향**은 잔존한다. 이에 따라 절대 수익 판정(나)은 상향 편향될 수 있으며, **상대 비교(가: `A1_D − B0_L_TP_FIRST`)**를 1차 판단 축으로 삼는다.
4. **검정력 한계 및 기본 결론:** 대형 코인 간 동조성으로 유효 독립 표본 수는 종목 수보다 적다. **통계적 유의성 미달 시 보류(`REJECT_OR_HOLD`)가 기본 결론**이며 사후 기준 완화를 금지한다.

---

## 2. 고정 전략 · 비교 팔 (Arms) — 단일 대안 (`m = 1`, B2② · Minor 7 반영)

- **대상 전략 및 공통 게이트:** 직전 확정본([DAILY_SMA20_EXPANSION_PREREG_20261208.md](DAILY_SMA20_EXPANSION_PREREG_20261208.md) §2)과 100% 동일 (`DAILY_SMA20`, H1 입력, `23:00 UTC` 마감 종가 vs 최근 20개 닫힌 일봉 SMA, `Ema200RegimeGate(0%)`, `RangeRegimeGate`, `BtcMarketGuard`, `maxHoldHours = 0`).
- **비교 팔 (다중비교 축소: `m = 1`):**

| 팔 | 위치 | 청산 규칙 | 역할 |
|---|---|---|---|
| **`B0_L_TP_FIRST`** | 공식 대조군 | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **고정 TP `8.0%`** · 전략 SELL ON (`SignalExitGate` ON) | 현행 LIVE `#203` 기준선 |
| **`A1_D`** | **유일한 공식 대안 (`m = 1`)** | ATR SL `clamp(1.5×ATR14_H1, 5%, 8%)` · **TP 상한 없음** · 전략 SELL ON (`SignalExitGate` ON) | **8% TP 캡 제거 단독 효과** 확증 검정 (`α = 0.05` 단측, Holm 미적용) |
| **`B0_L_SL_FIRST`** | 민감도 보고 전용 | `B0_L_TP_FIRST`와 동일 (장중 SL/TP 동시 터치 시 SL 우선) | **판정에 미사용 (Minor 7):** SL 우선 기준선 대비 결과가 뒤집혀도 공식 판정을 바꾸지 않으며, 동시 터치(`ambiguous`) 건수와 함께 참고 보고만 수행 |

- **실행기 팔 처리 명시 (B2②):** Java 하네스 코드 수정 0건을 유지하기 위해 `ExitStudyRunner`는 `-Dexitstudy.study=DAILY_EXPANSION`으로 실행한다. 이에 따라 `A3_D`·`A2_D` 산출물이 CSV에 기술적으로 기록되더라도, **공식 평가기(`evaluate_largecap.py`)와 최종 보고서에서는 `A3_D`·`A2_D`를 일절 열람·집계·보고하지 않고 `B0_L_TP_FIRST`, `A1_D`, `B0_L_SL_FIRST`만 사용한다.**

---

## 3. 미관측 대형 유동성 코인 패널 선정 및 사전 동결 규칙 (Pre-Run Freeze · B1 · Minor 2~4 반영)

가격·수익률·추세 지표를 **일절 보지 않고**, 아래 객관적·기계적 규칙만으로 백테스트 실행 전 패널을 동결한다(`scripts/exit_study/frozen/largecap_roster_freeze.json`).

### 3-1. 후보군 기계적 추출 규칙 (Look-Ahead 차단)
1. 업비트 공개 API `GET /v1/market/all?isDetails=true`에서 **`KRW-*` 마켓 전체**를 조회하고, 원본 응답 JSON을 조회 시각(UTC) 및 SHA-256과 함께 `scripts/exit_study/frozen/upbit_markets_snapshot_20261208.json`으로 동결한다(Minor 2).
2. 아래 마켓을 **자동 제외**한다(Minor 2):
   - **기열람 26종:** `roster_freeze.json`의 `panel_m_dev` 4종 + `panel_g_holdout` 21종 + `KRW-BLAST` 1종
   - **거래유의·경보 종목:** `market_warning == "CAUTION"` 또는 `market_event.warning == true` (최신 업비트 API `market_event` 스키마 우선 확인 후 구 필드 폴백)
   - **스테이블·법정화폐·금 페그 및 BTC/ETH 래핑·스테이킹 파생 토큰:** `KRW-USDT`, `KRW-USDC`, `KRW-DAI`, `KRW-TUSD`, `KRW-USDE`, `KRW-FDUSD`, `KRW-PYUSD`, `KRW-XAUT`, `KRW-PAXG`, `KRW-WBTC`, `KRW-WETH`, `KRW-STETH`, `KRW-CBETH`, `KRW-RETH`, `KRW-SOLVBTC` 및 영문/국문 마켓명에 `Wrapped`, `Staked`, `USD`, `Tether`, `Gold`가 포함된 토큰(실행 시 스크립트 로그에 제외 사유 전수 기록)
3. **유동성 순위 산정 시점 분리 (B1 해소):**
   - **`Panel L_unseen_full` 후보 순위:** 남은 KRW 마켓 전체에 대해 **Dev 시작 직전 30일**(`GET /v1/candles/days?to=2021-12-01T00:00:00Z&count=30`)의 누적 거래대금 합계(`sum(candle_acc_trade_price)`) 내림차순으로 정렬한다. 2021-12-01 이전 일봉이 0개인 신생 코인은 자동으로 `full` 후보에서 탈락한다.
   - **`Panel L_unseen_recent` 보조 후보 순위:** 위에서 Dev 이전 이력이 없어 탈락한 신생 코인 중, **Hold-out 시작 직전 30일**(`GET /v1/candles/days?to=2025-12-01T00:00:00Z&count=30`)의 누적 거래대금 합계 상위 10종을 별도 후보로 추출한다(Hold-out 결과와 완전 분리).
   - **동률 타이브레이커 (Minor 3):** 거래대금 합계가 동일한 경우 `market` 코드 알파벳 오름차순으로 결정한다.

### 3-2. 적격 필터 및 패널 동결 (Minor 3~4 반영)
1. **`Panel L_unseen_full` (공식 1차 패널 · 목표 `N = 12`종):**
   - `2021-12-01` 기준 30일 거래대금 상위 순위부터 최대 **30위**까지 순차적으로 H1 캔들(`[2021-12-01T00:00:00Z, 2026-12-07T00:00:00Z)`)을 수집하고, **백테스트 실행 전** 타임스탬프만으로 아래 3조건을 검사한다:
     1. **워밍업 (Minor 4):** Dev 시작(`2022-01-01T00:00:00Z`) 이전 유효 H1 봉 ≥ `500`개 (사실상 `2021-12-11` 이전 상장, 신규 스크립트에서 단위 테스트로 강제)
     2. **봉 충실도:** Dev·Hold-out 각각 `valid_bar_ratio >= 0.50`
     3. **B1 마감봉 결측 필터:** Dev·Hold-out 각각 `23:00 UTC` 20일 창 결측 강제 `HOLD` 비율 **`≤ 10.0%`**
   - **종목 수 확정 규칙 (Minor 3):** 상위 30위 이내에서 적격 종목이 12종 이상이면 상위 **`N = 12`종** 채택. `10~11`종이면 그 수(`N = 10` 또는 `11`) 그대로 진행. **`10`종 미만이면 실행 중단** 및 사전 등록 재검토.
2. **`Panel L_unseen_recent` (보조 보고 전용):**
   - `2025-12-01` 기준 30일 거래대금 상위 10종 신생 대형주 중, Hold-out 워밍업(≥ `500`봉) + Hold-out `valid_bar_ratio >= 0.50` + Hold-out 결측 HOLD `≤ 10.0%` 통과 종목. 통계 검정 없이 **Hold-out 방향 일치율만 보조 보고**한다.

---

## 4. 실행기 규격 고정 · 구간 · 비용 · 회계 통제 (B2①③④ 반영)

- **하네스 및 구간:** `ExitStudyEngine.java` (`ba6deb24`, 수정 0건).
  - **Dev:** `[2022-01-01T00:00:00Z, 2026-01-01T00:00:00Z)` (48개월)
  - **Hold-out (거시 반-오염 · 전략 미관측):** `[2026-01-01T00:00:00Z, 2026-12-07T00:00:00Z)` (11개월, **최종 1회만 실행**)
- **실행기 호환 매핑 고정 (B2①):** `CandleJsonGzLoader.java`의 4개 필수 키에 아래와 같이 매핑해 `scripts/exit_study/frozen/largecap_roster_freeze.json`을 생성한다:
  - `panel_g_dev` = `Panel L_unseen_full`
  - `panel_g_holdout` = `Panel L_unseen_full` (Dev와 동일 명단)
  - `panel_m_dev` = `[]` (빈 배열)
  - `panel_m_holdout` = `Panel L_unseen_recent`
- **캐시 및 BTC 캔들 무결성 고정 (B2③):**
  - 신규 캐시 디렉토리: `scripts/exit_study/cache_largecap/`
  - 기존 동결된 `scripts/exit_study/cache/KRW-BTC.json.gz`를 `cache_largecap/KRW-BTC.json.gz`로 복사한 뒤 SHA-256 (`1158be2c735415ea0bafedd36936eaf606c28c9bf155f8d3942386c870c3ad15`) 일치를 자동 검증한다.
  - 신규 수집 캔들 및 `largecap_roster_freeze.json`, `upbit_markets_snapshot_20261208.json` 전체의 SHA-256을 `scripts/exit_study/frozen/SHA256SUMS_LARGECAP.txt`에 동결 커밋한다.
- **출력 경로 독립 고정 (B2④):**
  - 기존 `scripts/exit_study/out_daily/`를 덮어쓰지 않도록 신규 출력 경로 **`scripts/exit_study/out_largecap/`**을 고정한다 (`-Dexitstudy.cache=.../cache_largecap -Dexitstudy.roster=.../largecap_roster_freeze.json -Dexitstudy.out=.../out_largecap -Dexitstudy.study=DAILY_EXPANSION`).
- **비용 2축 및 회계:** `MAIN 0.30%` (수수료 `0.05%` + 슬리피지 `0.10%` 편도) & `STRESS 0.50%` (수수료 `0.05%` + 슬리피지 `0.20%` 편도). 초기자본 `10,000,000 KRW/코인`, `investRatio = 0.80`, 동일 초기자본 독립 계좌 합산.

---

## 5. 성과 지표 · 부트스트랩 · 공식 판정 및 의사결정 매트릭스 (Minor 5~8 반영)

- **패널 시간블록 부트스트랩 (Minor 8):** Full(`Dev + Hold-out` 1,801일, 경계에서 초기자본 리셋 후 일별 수익률 연결 — `evaluate_daily_sma.py:216-258`와 동일 방식) `Panel L_unseen_full` 일별 평가 수익률 짝차이(`A1_D − B0_L_TP_FIRST`), 비중첩 공통 시간 블록 `L = 30일`(민감도 `L = 14, 60일`), `B = 2000`, 시드 **`20261210`**, 중심화 단측 p값(`m = 1`, Holm 미적용). 메타데이터 키는 `runner_git_sha`로 일치시킨다.
- **공식 판정 기준 (`Panel L_unseen_full × MAIN 0.30% × L = 30일`):**

| 구분 | 통과 조건 (모두 충족 시 통과) | 세부 정의 (Minor 5~8) |
|---|---|---|
| **(가) 개선 가치 (`A1_D` vs `B0_L_TP_FIRST`)** | ① Full `Panel L_unseen_full × MAIN 0.30% × L=30`에서 `δ > 0` 및 단측 **`p < 0.05`** (`m = 1`)<br>② **Hold-out 점추정**에서 `MAIN 0.30%`·`STRESS 0.50%` 모두 `A1_D − B0_L_TP_FIRST > 0`<br>③ Full 포트폴리오 `|MDD(A1_D)| ≤ |MDD(B0_L_TP_FIRST)| × 1.25`<br>④ **종목별 방향 일치율 (보조 필터):** Full `MAIN 0.30%` 기준 `A1_D − B0_L_TP_FIRST > 0`인 종목 수 **`≥ ceil(0.6 × N)`** | 하나라도 미달 시 **`REJECT_OR_HOLD`**.<br>`A1_D − B0_L_TP_FIRST == 0`은 미일치로 처리(Minor 5).<br>`L_unseen_recent`·`L=14/60`·`STRESS`·`B0_L_SL_FIRST` 결과는 **(가)-① 미달을 구제하지 못함**(Minor 7~8). |
| **(나) 수익 후보 자격 (`A1_D` 단독)** | ① Dev·Hold-out 양쪽 모두 `STRESS 0.50%`에서 포트폴리오 순수익 > 0 및 거래당 기대값(`expectancy_entry_pct`) > 0<br>② Hold-out `Panel L_unseen_full` 완료 왕복 합계(`PERIOD_END` 제외) **≥ 30건** **AND** 종목당 완료 왕복 수 **중앙값 ≥ 2건** (Minor 6)<br>③ Full · `MAIN 0.30%` 기준 단일 최고 월 기여 비중 **< 80%** | 미달 시 `표본 부족` 또는 `수익 자격 미달` 유보. 누적 수익 ≤ 0인 경우 최고 월 기여 비중은 `N/A`. |

### 5-1. 의사결정 매트릭스 (사전 고정)

| `Panel L_unseen_full` 공식 판정 | 사전 고정 결론 및 후속 행동 |
|---|---|
| **(가)+(나) 통과** | **대형 유동성 코인 TP 해제 후보 채택(오프라인):** ① `DAILY_SMA20 + A1_D` (TP 상한 제거)의 대형주 횡단면 일반화 근거 확보, ② `#203`(BTC) 및 대형 유동성 코인 대상 **별도 전향 Paper 검증(T0 선언)** 기획 자격 부여 (실전 `#203` 즉시 변경 금지, 별도 운영 승인 필수). |
| **(가) 통과 · (나) 미달** | **TP 8% 캡 열위 확인 · 알트 확장 보류:** 대형 유동성 코인에서 TP 상한 제거의 상대 개선은 확인되나 단독 알트 확장 자격은 미달. `#203`(BTC) 전용 TP 상한 제거 섀도우/Paper 비교 검토로만 범위 제한. |
| **(가) 미달 (`REJECT_OR_HOLD`)** | **기본 결론(`REJECT_OR_HOLD`):** 기존 `Panel M_exBTC`(3종)의 호성적은 소표본 우연으로 판정. `DAILY_SMA20 + A1_D` 규칙 변경·확장 전면 보류 및 현행 `#203` 규칙 유지. 사후 지표 변경·재실행 금지. |

---

## 6. 실행 전 체크리스트 (확정 후 진행 순서)
1. [x] Claude 사전 등록 초안 v1 검토 완료 (Blocker B1~B2, Minor 1~8 반영 → v2)
2. [ ] 사용자 사전 등록 확정 (`DRAFT v2` → `FREEZE` 커밋)
3. [ ] `scripts/exit_study/collect_largecap_unseen.py` 작성 및 `pytest` 단위 테스트(워밍업 ≥ 500봉, B1 결측 필터, 제외 규칙, 타이브레이커 검증) → 2021-12-01 기준 30일 거래대금 순위 스크리닝 + H1 수집 + BTC 복사·SHA 검증 + `largecap_roster_freeze.json` / `SHA256SUMS_LARGECAP.txt` 동결 커밋
4. [ ] `ExitStudyRunner` (`ba6deb24`, 수정 0건)로 `out_largecap/`에 Dev 실행 → Hold-out **단 1회** 실행
5. [ ] `evaluate_largecap.py` (`m = 1`, `A3_D`/`A2_D` 배제, `runner_git_sha` 일치) 실행 + 최종 보고서 작성 + Claude 교차 검증
