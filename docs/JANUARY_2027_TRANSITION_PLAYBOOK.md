# 2026-12-28 평가 → 2027년 1월 실전 전환 플레이북

본 문서는 12월 한정 실거래(`LIVE #217`, `DYNAMIC #96`)·보호 66세션(`PAPER #522..587`)·전향 모의 3트랙(`#607..637`)의 평가 결과를 **감정 개입 없이 기계적으로 판정**하고, 2027년 1월 실전 운용으로 안전하게 전환하기 위한 실행 절차서입니다.

---

## 1. 12월 28일~31일 평가 실행 순서 (총 3단계 · 10분)

### Step 1. 운영 DB 1-SSH 통합 리포트 추출 (100% READ ONLY)
```powershell
.\scripts\ops\report_december_evaluation_prod.ps1 -SavePath docs\evidence\december-evaluation-20261228\report-20261228.txt
```
- 단일 SSH + `BEGIN TRANSACTION READ ONLY; ... ROLLBACK;`
- 보호 66세션(`#522..587`)은 평가 개봉 승인 전까지 건수 전용(`[7/7-C]`) 유지

### Step 2. 오프라인 자동 판정 파서 실행 (네트워크 0회)
```powershell
python scripts/eval/parse_december_evaluation.py `
  docs/evidence/december-evaluation-20261228/report-20261228.txt `
  --out-json docs/evidence/december-evaluation-20261228/decision-20261228.json `
  --out-md docs/evidence/december-evaluation-20261228/decision-20261228.md
```
- **종료 코드 `0` (`READY_FOR_JAN_REVIEW`):** 실거래 정산·FD02 원장·보호 66세션 생존 게이트 전원 PASS.
- **종료 코드 `2` (`HOLD_FOR_INVESTIGATION`):** 안전/정합성 `FAIL` 존재 → 1월 자본 확대·백엔드 배포 즉시 보류 및 원인 규명 우선.

### Step 3. 보호 66세션(`PAPER #522..587`) 공식 1차 개봉 판정
- 사용자 명시 승인 후 12월 28일 기준 보호 66세션의 전략별 승률·Net PF·MDD·거래수를 집계해 아래 매트릭스로 1월 실전 승격/유지/퇴역 확정.

---

## 2. 기계적 Go / Hold / Retire 판정 매트릭스

| 대상 트랙 | 승격 / 확대 (GO) | 유지 · 관찰 지속 (HOLD) | 퇴역 / 중단 (RETIRE) |
|---|---|---|---|
| **실거래 인프라** (`#217`, `#96`) | `G_SETTLE=PASS` · `G_LEDGER=PASS` · 12월 누적 손실 ≤ 40,000원 | 경미한 운영 경고만 존재 (원인 파악 후 소액 유지) | 원장/수량 오차 또는 미설명 비상정지 재발 |
| **전향 Track A** (`A/B #607..624`) | 양 군 각 청산 ≥ 60건 & ON 군 Net PF·에쿼티 우위 | **청산 < 60건 (12/28 시점 예상)** → 1월에도 무변경 관찰 | 60건+ 충족 후 ON 군이 명확히 열위 |
| **전향 Track B** (`Arm C VT #625..633`) | 축소 진입 실증 + MDD 개선 확인 → 1월 실전 옵션 채택 검토 | 표본 부족 시 9쌍 무변경 관찰 지속 | 사이징 왜곡/예상 외 손실 확대 |
| **전향 Track C** (`Alpha #6 #634..637`) | H4 900봉 PASS + 실거래 모의 체결 검증 완료 → 1월 소액(1~2만원) 실전 파일럿 검토 | 거래 0건 또는 표본 극소(하락 레짐 대기 중) → 모의 유지 | 코드/체결 계약 이상 발견 |
| **보호 66세션** (`#522..587`) | 12/28 개봉 후 상위 전략(거래 충분·양수 기대값·MDD 기준 내) 선별 | 경계권 전략 추가 관찰 | 하위/열위 전략 FD17 3차 퇴역 |
| **FD14 전략 선택형 LIVE** | 12월 안전 게이트 PASS + 12/28 이후 **봉인 Holdout 1회 개방** 통과 시 1월 착수 | Holdout 미개방 또는 표본 보강 필요 | Holdout 기준 미달 시 착수 취소 |

---

## 3. 1월 실전 자본 · 한도 전환 체크리스트

1. **12월 시험 한도(`TrialCostCap` 50,000원) 정리:**
   - 12/22 기준 이미 ~47,598원(95%) 소진 상태.
   - 1월 지속 운영 확정 시 **새 월간 시험/운용 한도(예: 월 매수 한도·허용 손실 상한)**를 사용자 승인 후 `.env`에 명시 반영(자동 상향 금지).
2. **현재 실전 세션 처리:**
   - `LIVE #217` (`DAILY_SMA20`, 20,200원): 56일 기간 종료일 `2027-02-12`까지 유지 여부 결정.
   - `DYNAMIC #96` (`CMI_V2`, 10,000원): 1월 새 한도 적용 시 계속 운용 또는 전략 교체 결정.
3. **1월 백엔드 개선 패키지 병합 (격리 브랜치 `YamSaeng81/january-backend-prep-20261222`):**
   - 포함 항목:
     1) 텔레그램 4,096자 초과 자동 분할 전송 (`WF_BATCH_COMPLETE` 실패 해소)
     2) `/api/v1/trading/performance` `DYNAMIC REAL` 서버 요약 확장 (기존 LIVE 필드 하위호환 100%)
     3) FD13 `execution_drift_log` 지연 계측 설계서 (`docs/FD13_DRIFT_LATENCY_DESIGN_20261222.md`, V104는 별도 승인 후 적용)
   - 병합 조건: 실자금 열린 포지션 `0` · 미결 주문 `0` 확인 → `verify_release_gate.ps1` `G1~G9` PASS → 사용자 승인 후 증분 배포.
4. **1월 중기 리팩터링 (별도 승인):**
   - `PaperTradingService` 분해 1단계([설계서](PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md))
   - FD17 3차 전략 정리 (12/28 평가로 확정된 열위 전략만 순차 퇴역)
