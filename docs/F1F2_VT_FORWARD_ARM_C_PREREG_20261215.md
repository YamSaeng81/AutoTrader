# H1 F1+F2 × VolTarget(2.5%) 전향 모의투자 Arm C 사전 등록 부속서 (2026-12-15)

- **작성일**: 2026-12-15 (KST)
- **문서 지위 (가드 G1)**: 기존 A/B 사전 등록서([F1F2_FORWARD_AB_PREREG_20261215.md](F1F2_FORWARD_AB_PREREG_20261215.md), `T0 = 2026-12-15 08:29:00 KST`, `#607..615` ON vs `#616..624` OFF)는 **변경하지 않는다**. 본 문서는 Arm C(`F1+F2 + VolTarget`) 9세션 추가에 대한 독립 사전 등록 부속서이다.
- **근거 증거**:
  - [h1-f1f2-vt-validation-20261215.txt](evidence/h1-f1f2-vt-validation-20261215.txt) (`#114..#121` 256조합 정식 검증: Look-ahead Zero 거래수 100% 일치 `IN 664/164 · OOU 538/90`; `VT 2.5%` IN BT MDD `-12.77% → -8.64%` · Calmar `0.43 → 0.53` · 합산 순 PF `1.21 → 1.27` · IN WF OOS `-0.54% → +0.21%` · `gate_elig 2 → 5/32` · OOU BT 손실 `-7.26% → -2.72%` · OOU MDD `-15.48% → -7.99%`)
  - [h1-f1f2-vt-prestudy-20261215.txt](evidence/h1-f1f2-vt-prestudy-20261215.txt) (1차 체결 원장 기반 VT 사전 실증)

## 1. 실험 구성 (Arm C vs Arm B 동시 전향 9쌍)

- **대상 유니버스 (9쌍 = 3전략 × 3코인, 기존 A/B와 동일)**:
  - 전략: `COMPOSITE_MTF_BTC`, `COMPOSITE_MTF_MOMENTUM`, `COMPOSITE_MOMENTUM_ICHIMOKU_V2`
  - 코인: `KRW-BTC`, `KRW-ETH`, `KRW-SOL`
- **고정 공통 조건**: `timeframe = H1`, `paperExecutionMode = LIVE_ALIGNED`, 초기자본 `10,000,000 KRW`, `maxHoldHours = 24`, `stopLossPct = 5.0`, `enableTelegram = false`, v6 청산 규칙, `entryFilter.blockBtcBearMacro = true`, `entryFilter.minCoinRet24hPct = 3.0`.
- **단일 변수 (`volTarget`, 단일 고정값 — 중도 변경 금지)**:
  - **대조군 Arm B (`#607..615`, 기존 가동 중)**: `F1+F2 (3.0%)` ON, `volTarget` OFF
  - **실험군 Arm C (신규 9세션, 착수 후 ID 기록)**: `F1+F2 (3.0%)` ON + `volTarget.targetDailyVolPct = 2.5`, `volTarget.minScale = 0.25`
  - **2.5% 단일 고정 근거 (Codex 퀀트 2차 의견 합치)**: `VT 3.0%`는 IN BT 절대수익/Calmar(`0.56` vs `0.53`)가 근소 우세하나, `VT 2.5%`가 IN OOS MDD(`-3.89%` vs `-4.57%`)·OOU BT 손실/MDD(`-2.72%/-7.99%` vs `-3.31%/-9.37%`)·OOU OOS MDD(`-1.09%` vs `-1.30%`) 및 SOL 고변동 구간 방어에서 일관되게 우세하므로 방어 목적 전향 검증 단일값으로 `2.5%`를 고정한다.
- **공통 비교 시작 시점 (`T0_VT`, 가드 G5)**: Arm C 9세션 생성 완료 시각(KST)으로 고정하며, **Arm B(`#607..615`)와 Arm C 모두 `opened_at >= T0_VT` 이후 신규 진입한 거래만 비교**한다. (기존 A/B 리포트 `report_h1_f1f2_ab_prod.ps1` 및 `T0 = 08:29` 기준은 불변 유지 — 가드 G2)
- **운영 슬롯 예산 (가드 G7)**: 기존 `94/120` → Arm C 추가 후 `103/120` (상한 120 이내, 기존 66세션 `#522..587` 및 실거래 `LIVE #216` / `DYNAMIC #95` 완전 불변).

## 2. 사전 등록 판정 기준 (Arm C vs Arm B)

| 항목 | 판정 기준 및 계측 규칙 |
|---|---|
| **관측 기간 · 표본** | `T0_VT` 이후 최소 **12주** 경과 + Arm B·Arm C 각각 왕복 청산 **60건 이상** (2개 이상 코인 · 2개 이상 전략 각 10건+ 기여). 9세션이 신호·코인을 공유하므로 거래 간 비독립성을 전제로 주 단위 블록 관측. 36주까지 표본 미달 시 표본 부족 종료. |
| **진입 정합성 · VT 실작동 (가드 G6)** | 동일 `(전략, 코인)` 페어의 진입 시각 일치율 확인(Look-ahead/실행 오차 없음 검증) 및 Arm C 체결 중 `invested_krw / 가용자본 < investRatio` 비율과 `[VolTarget 적용]` 로그로 실제 비중 축소 작동 확인. |
| **핵심 성과 지표 (가드 G6)** | 단순 평균 거래수익률이 아닌 **KRW 가중 합산 순 PF**, **동일가중 9세션 합산 자산곡선 MDD**, **Calmar(순수익률 / \|MDD\|)**, **합산 순손익(KRW)**으로 판정. **통과 조건:** Arm C 합산 순 PF `≥ 1.15` AND Arm C 합산 순 PF `≥ Arm B`, Arm C 합산 MDD `≤ 10%` AND Arm B 대비 MDD 개선(또는 Calmar `≥ Arm B × 1.10`), 수수료·슬리피지 차감 누적 순수익 `> 0`. |
| **평가 루프 품질 감시 (가드 G8)** | `strategy_log` 기준 `회차 마감 뒤 도착` / `승인 실행 만료` 비율이 Arm C(또는 전체 모의 루프)에서 Arm B 대비 유의하게 악화되지 않을 것(103세션 확장 부하 점검). |
| **실전 승격 경로** | 현재 백테스트/WF에서 `strict_pass 0/32`이므로 **소액 실전 승격은 보류 유지**. 본 전향 모의 기준과 기존 A/B 기준을 충족한 뒤, 사전 지정 1코인·1전략 `LIVE` 소액부터 별도 승인 후 검토. |

## 3. 금지 사항

- 중간 성과나 체결 부족을 이유로 `targetDailyVolPct = 2.5`를 `3.0` 등으로 변경하거나 코인/전략을 중도 추가하지 않는다.
- 기존 66세션(`#522..587`) 중간 성과 열람 금지 및 기존 실거래(`LIVE #216`, `DYNAMIC #95`) 현상 유지.
- 전용 리포트([report_h1_f1f2_vt_armc_prod.ps1](../scripts/ops/report_h1_f1f2_vt_armc_prod.ps1))는 명시적 Arm C ID 목록과 `strategy_params ? 'volTarget.targetDailyVolPct'` 이중 조건으로만 집계한다(가드 G3).

## 4. 착수 기록 (확정)

- **운영 기준 HEAD**: `f3e03cb8` (`HEALTH=UP`, `LIVE #216` / `DYNAMIC #95` `RUNNING` 불변, 모의투자 슬롯 `94 → 103/120`)
- **Arm C 세션 ID (9세션)**: **`#625..633`** (`625,626,627,628,629,630,631,632,633`)
  - `KRW-BTC`: `#625` (`COMPOSITE_MTF_BTC`), `#626` (`COMPOSITE_MTF_MOMENTUM`), `#627` (`COMPOSITE_MOMENTUM_ICHIMOKU_V2`)
  - `KRW-ETH`: `#628` (`COMPOSITE_MTF_BTC`), `#629` (`COMPOSITE_MTF_MOMENTUM`), `#630` (`COMPOSITE_MOMENTUM_ICHIMOKU_V2`)
  - `KRW-SOL`: `#631` (`COMPOSITE_MTF_BTC`), `#632` (`COMPOSITE_MTF_MOMENTUM`), `#633` (`COMPOSITE_MOMENTUM_ICHIMOKU_V2`)
- **공통 기준 시각 `T0_VT` (KST)**: **`2026-12-15 12:58:00 KST`**
- **초기 비교 리포트 검증**: `2026-12-15 12:59:32 KST` (`report_h1_f1f2_vt_armc_prod.ps1`) — Arm B `9/9 RUNNING` vs Arm C `9/9 RUNNING`, G8 `deadline_late=0` / `expired=0` 정상 확인.
