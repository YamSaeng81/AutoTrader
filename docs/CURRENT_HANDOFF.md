# 현재 인계

**12-15 12:58 운영 증분 배포 완료 (`ccb63ab3 → f3e03cb8`) & Arm C(`F1+F2 + VT 2.5%`) 9세션 전향 모의투자 착수 완료:**
- **24/7 정식 검증 완료 (`#114..#121`, 8 Job / 256조합):** [h1-f1f2-vt-validation-20261215.txt](evidence/h1-f1f2-vt-validation-20261215.txt) — IN(`664/164`)·OOU(`538/90`) 거래수 100% 일치(Look-ahead Zero). `VT 2.5%`는 IN BT MDD `-12.77%→-8.64%`·Calmar `0.43→0.53`·PF `1.21→1.27`·WF OOS `-0.54%→+0.21%`(`gate_elig 2→5/32`), OOU BT 손실 `-7.26%→-2.72%`·MDD `-15.48%→-7.99%`로 방어력 우세(`VT 3.0%`는 IN BT `+5.51%`·Calmar `0.56`·PF `1.28`). `strict_pass 0/32`로 **소액 실전 보류 유지**, 방어 목적 `VT 2.5%` 전향 모의 Arm C 9세션(`94→103/120`) 착수 완료([부속 사전등록서](F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)).
- **운영 배포 완료 (`f3e03cb8`):** `/run-async` VT·필터 검증, FD10 모의 루프 관측 로그 + 3엔진 VT 적용 로그, FD04 `DYN_EMERGENCY` 재시도·드레인 + 5개 위험 경보 승격(`:873`, `:1072`, `:3381`, `:3410`, `:3799`), `BacktestService` `configJson` 및 `DynamicSessionController` `strategyParams` 노출(Claude 36/36 GO), 4엔진(백테스트·WF·모의·LIVE·DYNAMIC) 필터/VT UI·배지·`F1+F2+VT` 필터 완성(Codex 51/51 GO).
- **로컬 진행 중 (차기 배치):** ① FD04 2차(`web-api/Dockerfile` `exec java` + `deploy_incremental_to_prod.ps1` `-t 90` + `DynamicTradingService.java:4090` SL watchdog 15분 쿨다운, N17 가격 이상 예외 `(a)안`) Claude 검증 중 ② 차기 신규 알파(무기한선물 음수 펀딩비·할인 축소 → 현물 진입 신호) `scripts/funding_study/` 수집기·평가기·pytest Codex 구현 중.
- **H1 `F1+F2 (3.0%)` 전향 모의투자 A/B 9쌍 (`T0 = 2026-12-15 08:29:00 KST`):** 실험군 ON(`#607..615`) vs 대조군 OFF(`#616..624`), `KRW-BTC/ETH/SOL` × 3전략, `H1 LIVE_ALIGNED` 24h/SL5%. 주간 점검: `.\scripts\ops\report_h1_f1f2_ab_prod.ps1`. 파라미터·코인 중도 변경 금지. [사전 등록서](F1F2_FORWARD_AB_PREREG_20261215.md)

**12-10 15:02 실거래 2세션 재개 완료 (`LIVE #216` + `DYNAMIC #95` `RUNNING`):**
- **신규 `LIVE #216` + `DYNAMIC #95` 가동:** `#203`(`EMERGENCY_STOPPED`, 기록 보존)과 동일 파라미터로 `LIVE #216`(`DAILY_SMA20`/KRW-BTC/H1/20,200원/investRatio 0.995/maxInvestment 20,000/SL 5%) 생성 → 서버 `.env` 백업(`.env.bak-20261210`) 후 `TRIAL_COST_CAP_MEMBERS`에 `LIVE:216` 추가(누적 한도 50,000원 유지) + `SUPERVISION_LEASE_*` 4개 비활성화 → `backend` 1회 재기동(**`2026-12-10 15:02:39 KST`**, `/actuator/health` `UP`) → `LIVE #216` 및 `DYNAMIC #95`(`CMI_V2`/H1/10,000원) 모두 **`RUNNING`** 확인.
- **`DYNAMIC REAL` `EXCHANGE_DOWN` 패치 운영 배포 (`12-10 14:51`):** `LiveTradingService(@Order(10))` · `DynamicTradingService(@Order(20), 비트랜잭션 코디네이터 + closeOpenPositionsInTx + 정리 대기 안전망)` 패치 적용. [설계·리뷰 기록](EXCHANGE_DOWN_DYNAMIC_FIX_DESIGN_20261210.md)
- **인프라 정비 완료 (`12-10 14:17`):** Stage-C `docker-compose.prod.yml` 적용(5개 이미지 digest 고정 + `db`/`backend`/`grafana`/`prometheus` `127.0.0.1` 격리). [단계 C 완료 기록](INFRA_HARDENING_PLAN_20261208.md)

## 현재 접점 (2026-12-15 12:58 KST 운영 배포 `f3e03cb8` 기준)

| 접점 | 확인된 상태 · 기준 |
|---|---|
| 서버 소스·이미지 | `f3e03cb8` · Flyway V98 · `ExitRuleFormula.BACKTEST_RULESET_VERSION = 6` · 서버 compose `SHA-256: f4c40a97…826e` (5개 이미지 digest 고정) |
| 최신 실제 확인 | 2026-12-15 12:58 KST `/actuator/health` `UP` · `LIVE #216` + `DYNAMIC #95` `RUNNING` · 모의투자 `103/120` RUNNING (Arm C 9세션 추가) |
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
