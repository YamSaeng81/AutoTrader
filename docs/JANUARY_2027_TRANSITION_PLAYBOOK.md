# 2026-12-28 평가 → 2027년 1월 실전 전환 플레이북

본 문서는 12월 한정 실거래(`LIVE #217`, `DYNAMIC #96`)·전향 모의 3트랙(`#607..637`)의 평가 결과를 **감정 개입 없이 기계적으로 판정**하고, 2027년 1월 실전 운용으로 안전하게 전환하기 위한 실행 절차서입니다.

> **12/28 실측 완료 (2026-12-28 08:09:25 KST):** `READY_FOR_JAN_REVIEW` — 안전/정산/원장/자산곡선/건전성/보호66생존 전원 PASS. 근거: [report-20261228.txt](evidence/december-evaluation-20261228/report-20261228.txt) · [decision-20261228.md](evidence/december-evaluation-20261228/decision-20261228.md).

---

## 1. 12월 28일~31일 평가 실행 순서

### Step 1. 운영 DB 1-SSH 통합 리포트 추출 (100% READ ONLY) — ✅ 12/28 완료
```powershell
.\scripts\ops\report_december_evaluation_prod.ps1 -SavePath docs\evidence\december-evaluation-20261228\report-20261228.txt
```
- 단일 SSH + `BEGIN TRANSACTION READ ONLY; ... ROLLBACK;`
- 보호 66세션(`#522..587`)은 건수 전용(`[7/7-C]`) 유지

### Step 2. 오프라인 자동 판정 파서 실행 (네트워크 0회) — ✅ 12/28 완료
```powershell
python scripts/eval/parse_december_evaluation.py `
  docs/evidence/december-evaluation-20261228/report-20261228.txt `
  --out-json docs/evidence/december-evaluation-20261228/decision-20261228.json `
  --out-md docs/evidence/december-evaluation-20261228/decision-20261228.md
```
- **12/28 판정:** 종료 코드 `0` (`READY_FOR_JAN_REVIEW`) — `G_SECTIONS`·`G_SETTLE`·`G_LEDGER`·`G_EQUITY`·`G_PROT66`·`G_FWD_VT`·`G_ALPHA6` PASS, `G_FWD_AB` WARN(`3 < 60` → `KEEP_OBSERVING`).

### Step 3. 보호 66세션(`PAPER #522..587`) 사전등록 규율 유지 (중요 정정)
- [SUPERTREND_VALIDATION_PREREG.md](SUPERTREND_VALIDATION_PREREG.md) §5에 따라 보호 66세션(`T0 = 2026-10-01`)의 공식 종료·개봉 조건은 **"3개 팔(OFF/B/A) 모두 200거래 도달 공통 시점 또는 6개월(2027-04-01)"**이다.
- 따라서 **12/28에는 보호 66세션의 중간 성과를 개봉하지 않고 비열람을 유지**한다(`63 RUNNING / 3 STOPPED` 생존 건수만 확인).

---

## 2. 기계적 Go / Hold / Retire 판정 매트릭스 (12/28 실측 반영)

| 대상 트랙 | 12/28 실측 요약 | 판정 | 1월 행동 |
|---|---|---|---|
| **실거래 인프라** (`#217`, `#96`) | 미결 0 · 원장 오차 `0.0000` · 12월 누적 `-598원` (BTC `-16.76%` 대비 방어) | **GO** | 1월 실전 지속 운용 (`TrialCostCap` 증액은 [한도 런북](JANUARY_2027_TRIAL_COST_CAP_RUNBOOK.md) 준수) |
| **전향 Track A** (`A/B #607..624`) | ON `+0.32%` (3건, 승률 100%) vs OFF `+0.04%` (8건, PF 1.03) | **HOLD (`KEEP_OBSERVING`)** | 청산 60건 미달 — 1월에도 18세션 무변경 관찰 |
| **전향 Track B** (`Arm C VT #625..633`) | 3/3 전 진입 비중 축소 실증 (`800만→652만`, +235,032원) | **HOLD (`KEEP_OBSERVING`)** | 표본 추가 축적 후 실전 옵션 채택 판정 |
| **전향 Track C** (`Alpha #6 #634..637`) | 4/4 RUNNING, H4 `968봉`(≥900), 거래 `0건` (하락 레짐 차단) | **HOLD (`KEEP_OBSERVING`)** | 상승/횡보 전환 시 실모의 체결 검증 대기 |
| **보호 66세션** (`#522..587`) | `63 RUNNING / 3 STOPPED` (66/66 생존, 성과 비열람) | **LOCKED** | 3팔 모두 200거래 도달 또는 `2027-04-01`까지 비열람 유지 |
| **FD14 전략 선택형 LIVE** | 12/28 봉인 Holdout 개방: 10bps +15.84%(Sharpe 0.426) / 20bps +9.62%(Sharpe 0.323), §5 3지표 우위+보조 조건 충족 ([증적](evidence/fd14-holdout-20261228/README.md)) | **PASS_HOLDOUT (Gate 1)** | Gate 2 `PAPER` 전용 격리 프로토타입 검토 자격 획득(실전 투입 금지, ETH MDD·XRP 음수 별도 감시) |

---

## 3. 1월 전환 실행 체크리스트

1. **1월 실거래 매수 한도(`TrialCostCap`) 전환:**
   - 상세 절차는 [JANUARY_2027_TRIAL_COST_CAP_RUNBOOK.md](JANUARY_2027_TRIAL_COST_CAP_RUNBOOK.md)를 따른다.
   - **방안 A(권장):** 기존 `LIVE #217`(56일 ~`2027-02-12`)·`DYNAMIC #96`과 `EPOCH`를 유지한 채 `TRIAL_COST_CAP_CAP_KRW`만 증액(예: `50000` → `100000`).
2. **1월 백엔드 개선 패키지 메인 병합 및 증분 배포:**
   - 텔레그램 4,096자 자동 분할 전송 + `/api/v1/trading/performance` `DYNAMIC REAL` 서버 요약 확장 + FD13 지연 계측 설계서([FD13_DRIFT_LATENCY_DESIGN_20261222.md](FD13_DRIFT_LATENCY_DESIGN_20261222.md)).
   - Flyway 변경 없음(`V103` 유지), Compose `0c098dbe…c5c8` 불변, 실자금 열린 포지션 `0` · 미결 주문 `0` 상태에서 증분 배포(`deploy_incremental_to_prod.ps1`).
3. **1월 중기 리팩터링 (별도 승인):**
   - `PaperTradingService` 분해 1단계([설계서](PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md))
   - FD13 `execution_drift_log.latency_ms` V104 마이그레이션 별도 승인·적용
   - FD17 3차 전략 정리 (전향·보호 평가 종료 후 열위 전략만 순차 퇴역)
