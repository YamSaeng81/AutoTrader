# 현재 인계

**12-15 14:05 운영 증분 배포 완료 (`f3e03cb8 → e12f0879`, Flyway V99) & 차기 FD03 1차 / FE05 3차 / Next Alpha #2 준비:**
- **운영 배포 완료 (`e12f0879`, 2-SSH 무중단):**
  - **FD04 3·4차 마감:** `LIVE_EMERGENCY`("실거래비상") 재시도 승격 + LIVE SL 워치독 15분 쿨다운(`TradingConstants.SL_ALERT_COOLDOWN_MINUTES`) + 보호 매도 보류/추적 불가 잔고/`HeldMarkRefresher`/`PositionLimitMonitor` 4경로 승격 + 텔레그램 이력 로즈 배지 + `Dockerfile` `exec java` & `deploy_incremental_to_prod.ps1` 2-SSH 인라인 업로드·`-t 90`·`BACKEND_PID1=java` 검증(Claude 113/113 GO).
  - **FD01 풀스택 완료:** `V99__entry_pause_state.sql`·`EntryPauseService`·LIVE/DYNAMIC 매수 관문 차단(청산/손절/추적 유지) + 선택적 달력월(KST) 손실 한도(기본 `0` 비활성) + `/trading`·`/trading/dynamic` 제어 배너 및 대시보드·세션상세·리스크·계좌 읽기 전용 `EntryPauseNotice`(Claude 96/96 GO).
  - **FD15 1·2차 + FE05 1·2차 UI 완료:** 전략 코드분류/DB활성/허용주기 명확화, `/paper-trading` 전향 실험 요약 스트립(`#522..587` 제외), 판단 기록 차단·사이징 배지, 대시보드·`/trading/risk`(`PoolLossGuard` 사전 등록 기준 `3.0% / 15.0%` 및 `RISK_CONFIG_MISMATCH` 배너)·`/account` 라이트/다크 WCAG AA 및 0원/오류 분리(Codex 97/97 PASS).
- **Next Alpha #1 드롭 확정:** 무기한선물 음수 펀딩+베이시스 반등 24h 현물 매수는 개발 구간 Net PF `1.01`·Daily Sharpe `0.06`·AVAX/LINK 72% 편중·BTC/ETH 0건으로 홀드아웃 미개방 드롭([funding-basis-dev-20261215.json](evidence/funding-basis-dev-20261215.json)).
- **차기 진행 상태 (로컬 검증 완료·미배포 + 진행 중):**
  - ✅ **FD03 풀스택 완료(로컬 커밋, 미배포):** 백엔드 `V100__session_equity_snapshot.sql`·`SessionEquitySnapshotService`(기본 `enabled=false`, `#522..587` 수집 제외·API 403, Claude **110/110 GO**) + UI `SessionEquityCurveCard` & FE05 3·4차(`/performance`·`/paper-trading/history` 보호 66세션 차단, `/trading/history`·`/logs`·`/logs/signal-quality`, Codex **114/114 + 브라우저 14/14 PASS**, `ae53a63c`).
  - ✅ **FD02 풀스택 GO(BE 86/86 · FE 120/120, 커밋·배포 대기):** `V101__capital_ledger_event.sql` 실자금 Append-only 원장(`available_before_krw`·`id DESC` 인덱스·17곳 전수 연결) + 단건 조회 API(`GET /api/v1/trading/capital-ledger/{kind}/{sessionId}`) + LIVE/DYNAMIC `REAL` 전용 `SessionCapitalLedgerCard` 지연 로드 탭.
  - 🔒 **Next Alpha #2 구현·합성 검증 GO(8/8):** [사전등록서](KRW_BTC_DISCOUNT_PREREG_20261215.md) + `scripts/krw_btc_discount_study/` 수집·평가·합성 8테스트(Claude **8/8 GO**, `--window dev` 1회 평가 대기).
  - 🔄 **차기 우선 A 후보:** **FD06**(읽기 전용 공유 계좌 ↔ 세션 자본 대조 API + `LiveTradingService.detectUntrackedBalances` 결함 2건 별도 검토).
- **H1 `F1+F2 (3.0%)` 전향 모의투자 A/B 9쌍 (`T0 = 2026-12-15 08:29:00 KST`):** 실험군 ON(`#607..615`) vs 대조군 OFF(`#616..624`), `KRW-BTC/ETH/SOL` × 3전략, `H1 LIVE_ALIGNED` 24h/SL5%. 주간 점검: `.\scripts\ops\report_h1_f1f2_ab_prod.ps1`. 파라미터·코인 중도 변경 금지. [사전 등록서](F1F2_FORWARD_AB_PREREG_20261215.md)
- **H1 `F1+F2 + VolTarget (2.5%)` 전향 모의투자 Arm C 9세션 (`T0_VT = 2026-12-15 12:58:00 KST`):** `#625..633`, `KRW-BTC/ETH/SOL` × 3전략. 주간 점검: `.\scripts\ops\report_h1_f1f2_vt_armc_prod.ps1`. [부속 사전등록서](F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)

**12-10 15:02 실거래 2세션 재개 완료 (`LIVE #216` + `DYNAMIC #95` `RUNNING`):**
- **신규 `LIVE #216` + `DYNAMIC #95` 가동:** `#203`(`EMERGENCY_STOPPED`, 기록 보존)과 동일 파라미터로 `LIVE #216`(`DAILY_SMA20`/KRW-BTC/H1/20,200원/investRatio 0.995/maxInvestment 20,000/SL 5%) 생성 → 서버 `.env` 백업(`.env.bak-20261210`) 후 `TRIAL_COST_CAP_MEMBERS`에 `LIVE:216` 추가(누적 한도 50,000원 유지) + `SUPERVISION_LEASE_*` 4개 비활성화 → `backend` 1회 재기동(**`2026-12-10 15:02:39 KST`**, `/actuator/health` `UP`) → `LIVE #216` 및 `DYNAMIC #95`(`CMI_V2`/H1/10,000원) 모두 **`RUNNING`** 확인.
- **`DYNAMIC REAL` `EXCHANGE_DOWN` 패치 운영 배포 (`12-10 14:51`):** `LiveTradingService(@Order(10))` · `DynamicTradingService(@Order(20), 비트랜잭션 코디네이터 + closeOpenPositionsInTx + 정리 대기 안전망)` 패치 적용. [설계·리뷰 기록](EXCHANGE_DOWN_DYNAMIC_FIX_DESIGN_20261210.md)
- **인프라 정비 완료 (`12-10 14:17`):** Stage-C `docker-compose.prod.yml` 적용(5개 이미지 digest 고정 + `db`/`backend`/`grafana`/`prometheus` `127.0.0.1` 격리). [단계 C 완료 기록](INFRA_HARDENING_PLAN_20261208.md)

## 현재 접점 (2026-12-15 14:05 KST 운영 배포 `e12f0879` 기준)

| 접점 | 확인된 상태 · 기준 |
|---|---|
| 서버 소스·이미지 | `e12f0879` · Flyway V99 · `ExitRuleFormula.BACKTEST_RULESET_VERSION = 6` · 서버 compose `SHA-256: f4c40a97…826e` (5개 이미지 digest 고정) |
| 최신 실제 확인 | 2026-12-15 14:05 KST `/actuator/health` `UP` · `BACKEND_PID1=java` · `LIVE #216` + `DYNAMIC #95` `RUNNING` · 모의투자 `103/120` RUNNING |
| 실거래 세션 | **LIVE #216** (`DAILY_SMA20`/KRW-BTC/20,200원) **`RUNNING`** · **DYNAMIC #95** (`CMI_V2`/H1/10,000원) **`RUNNING`** · (#203 `EMERGENCY_STOPPED` 기록 보존) |
| 전향 모의 A/B/C | **A/B 9쌍 (`#607..615` ON vs `#616..624` OFF)** `T0 = 2026-12-15 08:29:00 KST` ([A/B 사전등록](F1F2_FORWARD_AB_PREREG_20261215.md)) · **Arm C (`#625..633`, `F1+F2 + VT 2.5%` 9세션)** `T0_VT = 2026-12-15 12:58:00 KST`, `RUNNING` ([Arm C 사전등록](F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)) |
| 안전 한도·감시 | `TRIAL_COST_CAP_MEMBERS=LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95,LIVE:216` (누적 50,000원 유지) · `SUPERVISION_LEASE` 비활성화(`.env.bak-20261210` 백업) · `EXCHANGE_DOWN` 시 LIVE+DYNAMIC 모두 자동 비상 정지 |
| 기존 66세션 (`522~587`) | 63 RUNNING / 3 STOPPED(`576~578` BLAST). **중간 성과 비열람 유지** |
| 인프라·노출 | `db(5432)`/`backend(8080)`/`grafana(3001)`/`prometheus(9091)` 전부 `127.0.0.1` 축소 완료 (`frontend :3000`만 외부 개방). SSH 터널로 접속 |
| 종합 검토 기록 | [PROJECT_REVIEW_20261208.md](PROJECT_REVIEW_20261208.md) (검토 기록이며 운영 승인·작업 규칙 변경 아님) |

## 계속 남기는 한계

- 현재 한계·제품 보완은 [현재 계획](LIMITED_LIVE_TEST_PLAN.md)의 미완료 목록을 따른다. 개발 완료 주장과 총괄 수용을 구분한다.
- 휴대폰 실제 수신, 옛 컨테이너 약 12:42~13:48 로그, 11-09 장애/관측 공백 원인은 해소로 바꾸지 않는다.
- 기존 66세션의 중간 성과 비열람과 T0·판정 기준을 유지한다. 새 전향 모의·A/B의 T0는 아직 없다.
- 세션587 중간 성과 출력은 비열람 편차다. 판단에 쓰지 않으며 후속 요청·출력에서 522~587을 제외한다.
- 세션 안 대기만으로 다음 회차 자동 실행을 보장하지 않는다. 미관측 구간을 감시로 기록하지 않는다.

## 이전 인계 찾기

- **2026-11-23~12-07 누적 인계 원문:** [CURRENT_HANDOFF_ARCHIVE_20261208.md](CURRENT_HANDOFF_ARCHIVE_20261208.md)
- **이전 날짜 인계·이력:** [11-12 아침 인계](OVERNIGHT_20261111_HANDOFF.md) 등 날짜가 붙은 파일은 당시 기록이다. 지난 실행 실패·정정·근거는 각 `evidence/` 폴더와 [PROGRESS 보존본](PROGRESS_ARCHIVE_20261112.md)에 남아 있다.

이 문서를 갱신할 때는 실제 마지막 읽기와 제출/수용 근거만 바꾸며 긴 판정 전문을 앞에 쌓지 않는다.
