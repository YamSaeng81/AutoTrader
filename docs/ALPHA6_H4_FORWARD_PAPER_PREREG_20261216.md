# Next Alpha #6 (`H4_TREND_EXPANSION`) 4종목 전향 모의투자 사전 등록서 (FREEZE)

- **작성일:** 2026-12-16 KST
- **상태:** `RUNNING` — **`T0 = 2026-12-16 22:52:33 KST`** (세션 `PAPER #634..637`, 12-17 공식 기록). 이전 상태 `READY_FOR_USER_START`(2단계 `PAPER` 전용 격리 이식 `1be6174b`).
- **선행 오프라인 검증 근거:**
  - 사전 등록 원문: `docs/ALPHA6_H4_TREND_EXPANSION_PREREG_20261216.md` (`FREEZE`)
  - 개발 구간(`2021~2024`, 7/7 통과): `docs/evidence/alpha6-h4-dev-20261216.json` (`+472.8%`, 샤프 `2.22`, MDD `11.12%`, 2022 MDD `11.01%`, PF `5.80`)
  - 봉인 홀드아웃(`2025~2026`, 1회 개방, 6/6 통과): `docs/evidence/alpha6-h4-holdout-20261216.json` (`+33.76%`, 샤프 `1.04`, MDD `14.47%`, 64거래, PF `1.86`, 4종목·2년 전원 양수)
  - 10개 연구 비교 및 승격 설계서: `docs/ALPHA_STUDIES_SUMMARY_20261216.md`, `docs/ALPHA6_H4_PROMOTION_DESIGN_20261216.md`

---

## 1. 고정 시험 구성 (중도 변경 금지)

| 항목 | 고정 값 |
|---|---|
| 전략 타입 | `H4_TREND_EXPANSION` (`StrategyCatalog`: `TRADABLE`, `readiness = BLOCKED`, `allowedTimeframes = [H4]`) |
| 타임프레임 | `H4` (UTC 00/04/08/12/16/20시 4시간봉) |
| 고정 코인 4종목 | `KRW-BTC`, `KRW-ETH`, `KRW-SOL`, `KRW-XRP` |
| 세션 모드 | `PAPER` 전용 (실자금 `LIVE`·`DYNAMIC`은 `BLOCKED`로 100% 차단) |
| 세션당 초기 가상 자본 | `1,000,000 KRW` × 4세션 (합계 `4,000,000 KRW`) |
| 워밍업·교차 입력 | 4종목 및 `KRW-BTC` H4 `900봉` 자동 동기화 (`MarketDataSyncService` · `PaperTradingService`) |
| 엔진 게이트 격리 | `isH4Trend(session)` 단일 술어로 `EMA200`·`RANGE`·`BlackSwan`·`BTC_MARKET_GUARD`·`EntryFilter`·고정 SL/TP·시간초과·`SignalExitGate` 우회 → 전략 자체 `BTC EMA180`·`HH48`·`ATR12>1.15*ATR72`·`LL24`·`Chandelier 3.5*ATR24` 규칙 전담 |
| 기존 운영 세션 무간섭 | `LIVE #216`, `DYNAMIC #95`, 전향 A/B/C(`#607..633`), 보호 66세션(`#522..587`) 변경·영향 0건 |

### 자본 구조 근사 차이 명시 및 오프라인 계량 기준선
- 오프라인 백테스트(`evaluate_alpha6_h4.py`)는 4종목이 하나의 공유 원금(`1.0`)에서 종목당 최대 `25%` (`computeTargetWeight`)를 배분한다.
- `PaperTradingService`는 세션별 독립 가상 잔고 구조이므로, 각 세션에 동일 원금 `1,000,000 KRW`(합산 `4,000,000 KRW`)를 배정하고 `availableKrw * computeTargetWeight(close, atr24)`(`<= 25%`)를 적용한다. 즉 합산 자본 대비 종목당 최대 노출이 `6.25%`(공유 자본 원형의 약 `1/4` 스케일)로 운용된다.
- 고정 평가기 규칙(`compare_capital_models.py`, 파라미터 변경 0%)으로 동일 캐시를 대조한 사전 계량 기준선([Dev 근거](evidence/alpha6-h4-capital-models-dev-20261216.json) · [Holdout 근거](evidence/alpha6-h4-capital-models-holdout-20261216.json)):

| 구간 | 모델 | 순수익률 | 샤프 | 전체 MDD | 2022 MDD | 완료 거래 | 순 PF |
|---|---|---:|---:|---:|---:|---:|---:|
| Dev (`2021~2024`) | 공유 자본 원형 (`1.0`) | `+472.77%` | `2.221` | `11.12%` | `11.01%` | `149` | `5.80` |
| Dev (`2021~2024`) | PAPER 4세션 독립 (`0.25×4`) | `+62.30%` | `2.096` | `3.65%` | `2.82%` | `149` | `4.88` |
| Holdout (`2025~2026`) | 공유 자본 원형 (`1.0`) | `+33.76%` | `1.037` | `14.47%` | — | `64` | `1.86` |
| Holdout (`2025~2026`) | PAPER 4세션 독립 (`0.25×4`) | `+8.39%` | `1.035` | `4.03%` | — | `64` | `1.94` |

- 두 모델 간 **거래 횟수는 100% 일치(`trade_count_diff = 0`)**하며 홀드아웃 샤프(`1.037` vs `1.035`)와 순 PF(`1.86` vs `1.94`, 4종목·2년 전원 양수) 구조가 그대로 보존된다. 전향 모의 평가 시 합산 수익률·MDD가 원형의 약 `1/4` 스케일로 나타나는 것은 정상 동작이며, 승격 판정 시 이 기준선과 대조한다.

---

## 2. 관찰 기간 및 사전 고정 판정 기준

- **개시 시각 (`T0`):** `555d1349` 이상 커밋 운영 배포 완료 후, 사용자가 4세션 생성을 승인·실행한 시각으로 고정 기록한다.
  - **공식 `T0` 기록 (2026-12-17):** `2026-12-16 22:52:33 KST` (`2026-12-16T13:52:33Z`). 4세션 `started_at`이 같은 초로 일치한다. 운영 서버는 그 시각 `99e88db3`(22:15 배포)이며 `555d1349`를 포함한다(`git merge-base --is-ancestor` 확인).

    | 세션 | 종목 | 타임프레임 | 상태(12-17 17:03 KST) | 원금 | `max_hold_hours` |
    |---|---|---|---|---|---|
    | `#634` | `KRW-BTC` | `H4` | `RUNNING` | 1,000,000 | 0 |
    | `#635` | `KRW-ETH` | `H4` | `RUNNING` | 1,000,000 | 0 |
    | `#636` | `KRW-SOL` | `H4` | `RUNNING` | 1,000,000 | 0 |
    | `#637` | `KRW-XRP` | `H4` | `RUNNING` | 1,000,000 | 0 |

  - 근거: 사용자 실행 `diagnose_emergency_stop_readonly.ps1` 출력 [4] (조회 `2026-12-17 17:03:32 KST`). [판정 기록](evidence/emergency-stop-20261217/README.md)
  - **H4 900봉 충족: 미확인.** 같은 출력의 봉 수 `0/FAIL`은 스크립트가 백테스트용 `candle_data`를 조회한 오류다. 실시간·모의 세션 시세는 `market_data_cache`(V13)에 저장된다. 두 스크립트(`diagnose_emergency_stop_readonly.ps1`, `report_alpha6_h4_forward_prod.ps1`)를 `market_data_cache`로 고쳤으며 다음 읽기에서 확인해 기록한다. 같은 출력의 백엔드 로그에 `KRW-BTC/ETH/SOL/XRP H4` 캔들 수집 완료 줄이 있어 수집 자체는 돌고 있다.
- **최소 관찰 기간:** Alpha #6 홀드아웃 리스크 프로파일(`max_underwater_days = 395일`, 월간 양수 비율 `29.2%`, 평균 보유 `6.4일`)상 단기 2~4주 횡보 손실로 조기 판단해서는 안 된다.
  - **1차 기술 정합성 점검 (`T0 + 30일` / `T0 + 90일`):**
    - 4종목 H4 보유 봉 수 `>= 900봉` 유지 여부
    - `KRW-BTC` H4 교차 입력 누락·시각 불일치 차단 빈도
    - 동일 기간 오프라인 `evaluate_alpha6_h4.py` 재현 대비 진입/청산 신호 일치율 `>= 95%`
    - 실제 모의 체결가 vs H4 다음 시가 슬리피지 괴리 계측
  - **실자금 승격 검토 게이트 (`T0 + 180일`):**
    1. 4세션 합산 완료 청산 거래 `>= 15건`
    2. 4세션 합산 순 Profit Factor `>= 1.20` 및 합산 순수익률 `> 0%`
    3. 4세션 합산 에쿼티 최대 낙폭(MDD) `<= 20.0%`
    4. 오프라인 재현 대비 신호 일치율 `>= 95%`
    5. 기술 장애(NPE, 900봉 미달, 미청산 고착) 0건
- **실자금 승격 절차:** 위 5개 게이트 충족 시에도 자동 실전 전환은 금지하며, 별도 소액 제한 실거래 계획서 작성 및 사용자 명시 승인 후에만 `StrategyCatalog` 등급 변경을 검토한다.

---

## 3. 읽기 전용 주간 점검 명령

```powershell
.\scripts\ops\report_alpha6_h4_forward_prod.ps1
```

- 단일 읽기 전용 SSH (`BEGIN TRANSACTION READ ONLY;`)로 `H4_TREND_EXPANSION` PAPER 세션 상태·거래·H4 900봉 현황·최근 신호 로그만 조회한다.
- 보호 66세션(`PAPER #522..587`)은 `id NOT BETWEEN 522 AND 587` 및 `strategy_name = 'H4_TREND_EXPANSION'` 조건으로 절대 조회하지 않는다.
