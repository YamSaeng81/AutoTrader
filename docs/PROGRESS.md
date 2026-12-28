# 최근 작업 이력

**12-28 08:09~14:31 12월 최종 평가 PASS (`READY_FOR_JAN_REVIEW`) & 1월 전환·FD14 Gate 2·FD13 V104·Phase 1~3 운영 배포 완료 (`5bd392e7`, 사용자 실행·수용, `paper_running=107`):**
- **12월 최종 실측 (`report_december_evaluation_prod.ps1`, 1-SSH READ ONLY):** 미결/정산대기 `0`, FD02 원장 오차 `0.0000`, FD03 미판정 `0`, FD05 자동 27+수동 8 전원 OK, 보호 66세션 `63R/3S`(성과 비열람 유지). BTC `-16.76%` 하락장에서 실거래 누적 `-598원`(허용손실 40,000원의 1.5% 미만). 전향 A/B ON `+0.32%`(3건) vs OFF `+0.04%`(8건, `KEEP_OBSERVING`), Arm C VT 3/3 축소 실증, Alpha #6 968봉 하락 방어. 근거: [리포트 원문](evidence/december-evaluation-20261228/report-20261228.txt) · [자동 판정](evidence/december-evaluation-20261228/decision-20261228.md)
- **1월 전환 패키지 + 후속 5트랙 구현:** 백엔드 개선 2종(텔레그램 4,096자 분할 + `DynamicPerformanceSummaryService`) 메인 병합, [1월 실거래 한도 런북](JANUARY_2027_TRIAL_COST_CAP_RUNBOOK.md)·[1월 전환 플레이북](JANUARY_2027_TRANSITION_PLAYBOOK.md) 정정, FD14 Holdout **`PASS_HOLDOUT`**([증적](evidence/fd14-holdout-20261228/README.md)) → **Gate 2 `PAPER` 전용 격리 프로토타입(`SELECTOR_TREND_OR_CASH`, `BLOCKED`, `H4`, 6봉 쿨다운)**([증적](evidence/fd14-gate2-paper-prototype-20261228/README.md)), **FD13 5차 `latency_ms` (Flyway `V104`) 계측·집계**([증적](evidence/fd13-drift-latency-v104-20261228/README.md)), **`PaperTradingService` Phase 1~3 분해 완결 (7종 전담 서비스, 2,465 → 938줄, 목표 `<= 1,000줄` 달성)**([Phase 1](evidence/paper-service-phase1-20261228/README.md)·[Phase 2](evidence/paper-service-phase2-20261228/README.md)·[Phase 3](evidence/paper-service-phase3-20261228/README.md)) 완료.

**12-22 09:33~15:30 프런트엔드 모던 미니멀 전면 리디자인·신규 2화면 무중단 배포(`2aad85db`) & 12/28 평가 자동화·1월 사전 준비 완결:**
- **프런트엔드 전면 리디자인 & 신규 2화면 (`082a8fbd` → `538214f6` → `2aad85db`, 백엔드 0변경):** 토스·업비트 모던 미니멀 전역 디자인 토큰·상단 4탭/허브 네비게이션·공용 프리미티브 6종 구축, 37개 전 라우트 100% 통일, 홈 `LIVE+DYNAMIC` 통합 및 `TrialCostCap` 게이지, `/trading/history`·`/performance` 동적 멀티코인 노출, 전 화면 한국식 수익률 색상(`+빨강/-파랑/0중립·흰색`, 반올림 `+0` 차단) 통일, 신규 `/paper-trading/forward`·`/admin/briefing` 및 `DecisionLog` 판단 요약 바 추가. Codex 3차 교차 감사 반영, `npm test 218/218` · `next build 37/37` · `G1~G9` PASS.
- **12/28 평가 준비·E2E·1월 백엔드 격리 준비:** 오프라인 평가 자동 판정 파서(`scripts/eval/parse_december_evaluation.py`) + [1월 전환 플레이북](JANUARY_2027_TRANSITION_PLAYBOOK.md), Playwright 브라우저 E2E 스모크, AST Graphify 갱신·임시 `fe-*` 워크트리 정리, 1월 백엔드 개선 3종 격리 브랜치(`YamSaeng81/january-backend-prep-20261222`) 사전 준비.

**12-22 08:30 아침 건전성·알림/정산 실측 PASS & FE 단독 무중단 증분 배포 완료 (`ba6eb109 → a6da645a`, 사용자 실행, 수용):**
- **알림·정산 대조 실측 (`verify_december_reconciliation_and_alerts_readonly.ps1`):** `DYNAMIC #96` `07:05` `CLOSED(0원)`은 `KRW-CFG`(8,054원)의 `ENTRY_REJECTED`(12월 누적 매수 원가+수수료 `37,644원` + prior `~9,954원` ≈ `47,598원` 도달로 50,000원 한도 잔여 `~2,400원` 정상 보호). 운영·위험·브리핑 알림 100% 전달, FD02 원장 오차 `0.00`, 미해결 불일치/정리/미결 주문 전부 `0`. 근거: [실측 원문](evidence/december-reconciliation-alerts-20261222.txt)
- **무중단 FE 배포 (`-FrontendOnly`, `a6da645a`):** `backend Up 18h` 무중단 유지, `FRONTEND_HTTP=307`, compose `0c098dbe…c5c8`·Flyway V103 불변(FD13 `DecisionEvidenceCard` 차단 사유 한국어 라벨 반영). `deploy_incremental_to_prod.ps1`에 Frontend 30초 대기 루프 추가 및 `BaseCommit=a6da645a` 동기화.

**12-21 야간 자율 작업 완결 (B-1 FD14 사전 설계·시뮬레이터 + B-2 FD10 격리 스케줄러 실측 + B-3 FD13 FE 라벨·FD08 3종 통일·분해 설계, 운영 접속·매매 변경 0회):**
- **FD14 사전 설계 & Dev 전환 시뮬레이터:** `scripts/fd14_selector_study/` (`pytest 9/9 PASS`, Codex 감사 시계 역전 지적 즉시 수정·회귀 테스트 추가) 및 [설계서](FD14_STRATEGY_SELECTOR_DESIGN_20261221.md) 완료(Holdout 봉인 유지, `FORCE_ROTATE` 폐기 확정, `SELECTOR_TREND_OR_CASH` 20bps 거래 -34%·비용 -38%·샤프 `1.430`).
- **FD10 격리 스케줄러 실측 (Claude #1):** `Fd10SchedulerIsolationRecoveryTest` 포함 15/15 PASS(일반 풀 8/8 포화 중 `criticalTaskScheduler` 최대 지터 `11ms`, 지연/예외 회복 `61ms`, 누수 0).
- **B-3 마감 (Claude #2):** FD13 FE 차단 사유 한국어 라벨(`npm test 202/202`·`tsc`·`next build`), 잔여 운영 3종 스크립트 FD08 통일(원격 SQL SHA-256 100% 불변, `23/23 PASS`), [PaperTradingService 분해 설계서](PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md), G6/G8 통합 및 Graphify AST 증분 갱신 완료. 근거: [야간 인계 보고서](evidence/overnight-summary-20261222/README.md) · [최종 게이트](evidence/overnight-summary-20261222/release-gate-20261222.json)

**12-21 14:36 코드 전용 AST Graphify 갱신 · FD16 3차 실제 운영 백업 격리 복원 실측 PASS (`0defc159` · `7dc18ada`, 사용자 실측·로컬 도구):**
- `.graphifyignore` 추가(프로덕션 544파일 전용 AST Fast Path, LLM 0토큰, 4,527노드·13,839엣지·175커뮤니티, 쿼리당 292.5x 절감).
- FD16 3차(`verify_backup_integrity.ps1` FD08 연동 + `run_isolated_restore_drill.ps1` V103 확장 + `test_fd16_restore_drill.ps1` 66/66 PASS + G8 통합): 운영 최신 백업 `backup_20261221_051637.sql.gz`(175.6 MB, 원본 1.46 GB, `SHA-256 803f37c4…8274`)을 `--network none` 격리 `timescaledb@sha256:b2618032…` (`PG 15.13` / `TSDB 2.25.2`)에 오류 0건 복원 실측 완료(V103 14테이블·3컬럼·Flyway V103 실패 0·FD07 exit_reason 미지값 0·보호 66세션 66/66 일치·행 수 12항목 확인, 성과 0조회). 근거: [FD16 복원 훈련](evidence/fd16-restore-drill-20261221/README.md) · [백업 무결성](evidence/fd16-restore-drill-20261221/backup-integrity.json) · [복원 실측](evidence/fd16-restore-drill-20261221/restore-drill-result.json)
- 12월 말(12-29~31) 종합 평가 1-SSH 읽기 스크립트(`report_december_evaluation_prod.ps1`, 7섹션·단일 READ ONLY·보호 `#522..587` 성과 이중 제외) 및 오프라인 회귀 테스트(`test_december_evaluation_report.ps1` 34/34 PASS)·G8 통합 완료. 근거: [12월 평가 사전점검](evidence/december-evaluation-preflight-20261221/README.md)

**12-21 13:54 운영 증분 배포 완료 (`be4701d5 → ba6eb109`, 사용자 실행, 수용):**
- FD07(`ExitReasonAttributeConverter`·V103 롤백 게이트)·FD08(공용 실행 경계 가드)·FD09(G8/G9/G4 릴리즈 게이트 11/11 PASS)·FD12(엔진 계약 명세·패리티 39/39)·FD13 3·4차(`DecisionEvidenceCard` 3화면·보호 `#522..587` 0요청 차단)·FD17 1·2차(`COMPOSITE_MTF_BTC_STRICT` 퇴역·죽은 `TEST_TIMED` 버튼 제거) 운영 반영 완료. Flyway V103·compose `0c098dbe…c5c8` 불변, `LIVE #217`·`DYNAMIC #96` `RUNNING`, `paper_running=107`, HTTP 307. 증분 배포 `BaseCommit=ba6eb109` 동기화. 근거: [릴리즈 게이트](evidence/release-gate-final-20261221.json) · [FD17 2차](evidence/fd17-phase2-retirement-20261221/README.md)

**12-21 13:44 FD17 2차 퇴역 완료 & Codex 교차 감사 반영 (로컬 제출·미배포):**
- `COMPOSITE_MTF_BTC_STRICT` 실행 레지스트리 퇴역(`122ca266`, 과거 DB 키 호환 보존) + `trading/page.tsx` 죽은 `TEST_TIMED` 실전 버튼 제거(`2fa0e05f`). Codex 경량 교차 감사(`be4701d5..HEAD`)에서 운영 매매 무오염·FD07·FD17 호환성 GO, FD13 FE `sessionType` 소문자/공백 정규화 갭 지적 즉시 보완. 근거: [FD17 2차](evidence/fd17-phase2-retirement-20261221/README.md)

**12-21 13:34 후속 개발 Wave 3(FD09·FD12·FD13 4차 FE) 및 운영 DB 실측 2건 완료 (로컬 제출·미배포):**
- 운영 DB 실측(`cccf1e86`): FD17 2차 삭제 가능 후보(`COMPOSITE_MTF_BTC_STRICT`·`H4_SQUEEZE_BREAKOUT`) vs 유지 대상(`COMPOSITE_MOMENTUM_ICHIMOKU`·보호 66세션 `MTF_MOMENTUM_CLOSED`) 확정, FD07 V103/enum 비호환 0건·정상 `STOP_ACTIVE_STATE` 확인.
- Wave 3(`13d4398a`·`d7778130`): FD09 G8(1.3s)/G9(2.6s, 36,547파일 위반 0) 릴리즈 게이트 강화, FD12 계약 명세([ENGINE_CONTRACT_SPEC_FD12.md](ENGINE_CONTRACT_SPEC_FD12.md)) + Java 패리티 39/39 PASS, FD13 4차 FE `DecisionEvidenceCard` 3화면 연동(`npm test` 198/198 · `tsc` 0 · `next build` PASS). 근거: [FD09·FD12](evidence/fd09-fd12-gate-contract-20261221/README.md) · [FD13 FE](evidence/fd13-fe-decision-evidence-20261221/README.md)

**12-21 13:01 후속 개발 Wave 1·2 로컬 구현·통합 검증 완료 (`aaf08bcf`·`81ccacae`·`382cad95`, 로컬 제출·미배포):**
- Codex+Claude 병렬로 FD08(실행 경계 공용 가드 PS/Bash·23/23 PASS·PS1 49개 BOM/파서 0오류), FD17 1차(27키 분류 정비·운영 DB 최소 식별 스크립트·코드 삭제 0건), FD07(`ExitReasonAttributeConverter` 미래값 폴백·V103 롤백 호환성 게이트), FD13 3차(`GET /api/v1/logs/decision-evidence` 설정 출처/국면/차단/드리프트 요약·보호 66세션 403 차단) 구현. Flyway 0건·매매 로직 0변경, 통합 Java 7스위트 + PS1 테스트 전원 PASS. 근거: [FD08](evidence/fd08-ops-exec-boundary-20261221/README.md) · [FD17](evidence/fd17-strategy-review-20261221/README.md) · [FD07](evidence/fd07-rollback-compat-20261221/README.md) · [FD13](evidence/fd13-decision-evidence-20261221/README.md)

**12-21 12:43 전향 모의 1주 차 통합 리포트 · 상태 문서/테스트 정리 (사용자 읽기 실행, 수용):**
- 1-SSH 통합 리포트(`report_forward_weekly_prod.ps1`, UTF-8 BOM 보정)로 H1 A/B(18/18 RUNNING, ON `+0.18%` vs OFF `-0.58%`, 필터 첫 분기 확인)·Arm C(VT 2.5% 축소 `800만→656만` 최초 실증, G8 0/0)·Alpha #6(4/4 RUNNING, H4 `927봉` PASS, BTC EMA180 차단 정상)·실거래 `#217/#96` RUNNING 확인. `EntryPriorityRoundsTest` 시계 고정 10/10 PASS(프로덕션 0변경), `CURRENT_HANDOFF` 접점 최신화. 근거: [리포트 원문](evidence/forward-weekly-report-20261221.txt) · [사전검증](evidence/forward-weekly-preflight-20261221/README.md)

**12-21 10:13 헬스 오탐 개선 배포 (사용자 실행, 수용):**
- `4a1f090e → be4701d5`: 상태 점검 단독 실패는 DOWN 선언 보류(시세 REST·WS 교차 확인), 점검 연결 재생성. #217·#96 RUNNING 유지. 근거: [판정·구현](evidence/exchange-health-false-positive-20261221/README.md)

**12-21 09:34 주말 점검 (사용자 읽기 전용, 수용):**
- 12-21 03:45 시세 장애 재발에 새 판정이 처음 실동작: #217 무노출 보류·RUNNING 유지, #96 노출 정지·청산(주말 실현 +76 KRW). FD05 4일 무경보로 활성화 확인 종료. 03:45 DOWN은 상태 점검 단독 실패(오탐) 판정, #96 사용자 재개. 근거: [현재 인계](CURRENT_HANDOFF.md) · [오탐 판정](evidence/exchange-health-false-positive-20261221/README.md)

**12-18 11:07 실거래 재개·FD05 활성화 (사용자 실행, 수용):**
- `2c6ec2ce → 4a1f090e` 배포, `LIVE #217`·`DYNAMIC #96` `RUNNING`, FD05 워치독 ON(compose `0c098dbe…c5c8`). FD05 스크립트 bash 정규식 회귀 `8ab7b899` 수정. 근거: [유지보수 창 기록](evidence/maintenance-window-20261218/README.md)

**12-18 실거래 재개 준비 (사용자 결정 반영 → 위 항목으로 실행):**
- 시세 장애 시 무노출 실자금 세션은 정지 대신 신규 진입 보류 + B2 + B1 + FD05 스크립트 보완 통합(`claude/outage-hold-b1b2-fd05-20261218`), web-api 전체 1,967건 실패 1(기존 날짜 의존). 근거: [유지보수 창 절차](evidence/maintenance-window-20261218/README.md) · [판정 개선](evidence/exchange-outage-hold-20261218/README.md)

**12-17 17:08 05:50 비상정지 원인 판정·Alpha #6 T0/900봉 확정 (사용자 진단 출력 2회 기준, 제출):**
- 원인: 업비트 시세 계열 약 4분 무응답(헬스·REST·WS 동시 정지, 주문 API 정상) → 헬스 DOWN → #216·#95 정지(#95 청산). `d2a10986` 직접·간접 배제. Alpha #6 `T0 = 2026-12-16 22:52:33 KST`(`#634..637`), H4 900봉 4/4 PASS. 근거: [판정](evidence/emergency-stop-20261217/README.md) · [사전등록서](ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md)

**12-17 오전 05:50 비상정지 원인 진단 준비 (Claude+Codex 3작업자, 운영 접속 0회, 제출 — 원인 판정은 진단 출력 대기):**
- 진단 스크립트 사전 검증·보정(SQL 실패 시 로그 계속, 보호 세션 필터 정밀화, Alpha #6 900봉 PASS/FAIL), 비상정지 코드 경로·로그 판정표, FD05 활성화 사전 검토(compose 변경·재기동 포함 → 보류 권고). 근거: [진단 사전 검증](evidence/emergency-stop-20261217/DIAGNOSE_SCRIPT_PREFLIGHT.md) · [판정표](evidence/emergency-stop-20261217/CODE_PATH_ANALYSIS.md) · [FD05](evidence/fd05-activation-preflight-20261217/README.md)

**12-16 22:15 2차 운영 증분 배포 완료 (`321ec068 → 99e88db3`, Flyway V103 · compose `56283f2b…896a` 유지, 릴리즈 게이트 G1~G7B 전원 PASS):**
- **Next Alpha #6 (`H4_TREND_EXPANSION`) 2단계 `PAPER` 전용 격리 이식 (`1be6174b`, Claude Wave 20/21/24 GO):** `StrategyCatalog` `readiness=BLOCKED`(실자금 100% 차단), `MarketDataSyncService` H4 900봉·`KRW-BTC` 자동 포함, `PaperTradingService` `isH4Trend` 단일 술어 격리(3게이트·고정 SL/TP·SignalExitGate 우회, Flyway 0건), 격리 7 + E2E 5 = 12/12 PASS. 전향 모의 사전등록서·자본 모델 비교 진단(`compare_capital_models.py`, Holdout 64/64 거래 일치·Sharpe `1.037` vs `1.035`·PF `1.86` vs `1.94`)·읽기 전용 점검 스크립트([사전등록서](ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md) · `report_alpha6_h4_forward_prod.ps1`) 완료.
- **FD16 2차 FE HMAC-SHA256 세션 & 외부 링크 가드 (`53eadba6`, FE 187/187 PASS, Claude Wave 19 · Wave 36 GO):** `sessionToken.ts`(`v1.<exp>.<nonce>.<sig>`, 7일 만료, 옛 원문 쿠키 거부 — 배포 후 1회 재로그인 필요), `login/route.ts` 전역 30/분 + IP 10/분 제한, `safeUrl.ts` `http/https` 스킴 가드(`news-sources`·`reports`), 미사용 `api.ts` `stopAll` 제거.
- **24/7 안정성·보안 P1/P2 일괄 하드닝 (Wave 22~36, Python 179 · Java 4모듈 · FE 187 전원 PASS):** 보호 66세션(`#522..587`) 백엔드 `stop`/`stopAll` 정지 차단(409 CONFLICT), `UpbitWebSocketClient` 중복 재연결 차단·세대 번호·half-open abort·공유 `HttpClient`·60초 Ping, `UpbitRestClient` 공개 GET 전용 429/5xx 재시도(404 비재시도·`POST /orders` 무간섭), `AsyncConfig` `AbortPolicy` + `BacktestJobService` 6경로 실패/취소/조합 상한 200 + `GlobalExceptionHandler` `503 QUEUE_FULL`, `DataCollectionService` 동시 수집 중복 방지, `BacktestController`/`DataController`/`CsvExportService` 입력 상한·CSV 수식 방어·무필터 50,000행 상한, `PaperSessionPromotionService` 알림 집합 정리, 통합 읽기 전용 운영 점검 스크립트(`verify_prod_health_readonly.ps1`), 실거래 경로 이월 백로그([안정성 백로그](STABILITY_AUDIT_BACKLOG_20261216.md) · [게이트 증적](evidence/release-gate-final-20261216.json)).

**12-16 14:52 운영 증분 배포 완료 (`f2e1e71d → 321ec068`, Flyway V103 유지) · FD16 백업 무결성 실측 PASS · Next Alpha #6 `PASS_HOLDOUT`:**
- **Next Alpha #1~#10 완결 & Alpha #6 (`H4_TREND_EXPANSION`) `PASS_HOLDOUT` (`8bdf609f`, `59d6e92c`, Python `176/176 PASS`):** Dev 7/7(`+472.8%`, 샤프 `2.22`, MDD `11.12%`, 2022 MDD `11.01%`, PF `5.80`) + 봉인 Holdout 6/6(`+33.76%`, 샤프 `1.04`, MDD `14.47%`, 64거래, PF `1.86`, 4종목·2년 전원 양수) 통과. 1단계 `strategy-lib/H4TrendExpansionStrategy.java` 포팅(전역 미등록, Python `1e-9` 교차 검증) 및 승격 설계서 완료. `#4/#10 DROP_HOLDOUT`, `#5/#7/#8/#9 DROP_DEV`([비교표](ALPHA_STUDIES_SUMMARY_20261216.md) · [승격설계](ALPHA6_H4_PROMOTION_DESIGN_20261216.md)).
- **FD11 1~3차 풀스택 · Grafana 30패널 · FE 5대 관측 허브 (`d2bf00d9`, `5033eacd`):** `DataQualityObservabilityService`(60초 TTL 불변 캐시, 거래 입력/보조 뉴스 분리, 404 백로그·24h 뉴스) + 초경량 인메모리 Prometheus Gauge 4종(`DataQualityMetricsBinder`, DB 조회 0건) + Grafana 30패널(FD10 깨진 4제목 UTF-8 복구, 겹침 0) + `/admin/health-check` 3축 스트립 및 5대 관측 화면 상호 연결.
- **FD16 보안·백업 실측 · 안정성 P2 · FD12 패리티 · FD09 릴리즈 게이트 (`321ec068`, FE `182/182`, Claude GO):** `ApiTokenAuthFilter` 상수시간 비교, `ReportController` 조회/PUT 마스킹 이중 방어, FE 공개 진입점(`:3000`) `/api/v1/*` 화이트리스트·`?`/`#` 재인코딩·헤더 격리·로그인 `timingSafeEqual`/속도제한·보안 헤더 3종, `core-engine` 수치 경계 P2 4건·`UpbitCandleCollector` 인터럽트 전파·`TelegramNotificationService` `ConcurrentLinkedQueue`, `EngineBehaviorParityTest`(Backtest/LIVE/PAPER), `verify_backup_integrity.ps1` 운영 실측 PASS(`173.5 MB`, 보존 9개, 디스크 `49%`, `gzip -t`·덤프 마커 OK), `verify_release_gate.ps1` `G1~G7B` 전원 PASS([게이트 증적](evidence/release-gate-20261216.json)).

**12-16 13:35 운영 증분 배포 완료 (`fdce61c5 → f2e1e71d`, Flyway V103 유지) & Next Alpha #3 드롭 확정 (`53da0470`):**
- **FD10 2차 (`criticalTaskScheduler` 분리):** 5초 핵심 안전망 4종(`reconcileClosingPositions`, `pollRestTickerFallback`, `reconcileDynamicClosingPositions`, `pollActiveOrders`)을 전용 풀(`poolSize=4`, `@Primary` 미사용으로 `@Async` 격리 유지)로 분리하고, `RuntimeMetricsBinder` 이름 기반 다중 풀 조회 + `schedulerPools` API 노출 반영.
- **FD05 2차 (워치독 출처 보완 & 활성화 스크립트 준비, N03 무변경):** `ScheduledJobWatchdogService`에 `trigger_source='SCHEDULED'` 판정을 적용해 수동(`MANUAL`) OK의 예약 누락 은폐를 방지하고, 내일(12-17) 1일 축적 확인 후 사용할 `scripts/ops/activate_fd05_watchdog_stagec_prod.ps1` 준비 완료(워치독 기본 `OFF` 유지).
- **FD13 2차 (엔진 0변경 · 회귀 고정, 백엔드 9스위트 106/106 PASS):** 전향 A/B(`#607..633`)·N13 대조군·기존 66세션 보존을 위해 HOLD 덮어쓰기 변경을 보류하고 LIVE/PAPER/DYNAMIC/동등성 `wasExecuted`·`blockedReason` 회귀 테스트 추가.
- **Next Alpha #3 (`D1 Donchian 20/10 + 변동성 타겟팅`, `pytest 11/11 PASS`):** 개발 구간(`2021-01-01 ~ 2024-12-31`, 10종목 100% 커버리지) 6/7 통과(거래 230건·Sharpe `1.75`·Net PF `3.56`·스트레스 PF `3.43`·전체 MDD `24.50%`·상위 1종목 제외 PF `2.88`)했으나 2022년 약세장 단독 MDD **`20.79%`**(`≤ 20.0%` 초과)로 홀드아웃 미개방·튜닝 없이 **`DROP_DEV`** 확정([사전등록서](D1_TREND_PREREG_20261216.md) · [근거](evidence/d1-trend-dev-20261216.json)).

**12-16 09:59~13:00 운영 증분 배포 완료 (`98e21b8d → 58a63d47 → fdce61c5`, Flyway V102·V103) — FD10·FD13·FD05 1차 + FE05 6~10차(전체 완결) + 시퀀스 갭 거짓 양성 해소:**
- **시퀀스 갭 거짓 양성 해소 (`fdce61c5`, 22/22 PASS):** V8 `paper_trading."order"`(`LIKE public."order" INCLUDING ALL`)가 `public.order_id_seq`를 공유해 모의투자 거래 시 매일 발생하던 거짓 양성(`11→15→16→17`, 실제 롤백 0건)을 `OrderRepository.findOrderSequenceGap()`의 `GREATEST(MAX(public."order".id), MAX(paper_trading."order".id))` 보정으로 해소.
- **FD10 1차 관측성 (Claude 60/60 + 추가 회귀 6종 PASS):** `ObservingThreadPoolTaskScheduler`·`SchedulerObservabilityRegistry`·`RuntimeMetricsBinder`·`RuntimeObservabilityController` + Grafana 대시보드 23패널 확장(겹침 0건). 매매 엔진 본문 0변경.
- **FD13 1차 체결 드리프트·원천 기록 (`6743804c`, 88/88 PASS):** `V102__execution_drift_precision_and_order_id.sql` 정밀도 `(20,8)`·`order_id` 멱등 키, `afterCommit` + `REQUIRES_NEW` 격리, `DYN_PAPER` 경보 배제, 강제 정지 최신 시세 보강, `wasExecuted`/`ema200Pass` 수정 및 `LogController`·`PaperTradingController` 기존 DB 열 노출.
- **FD05 1차 건전성·브리핑·무응답 워치독 (89/89 PASS):** `V103__health_snapshot_status.sql` (`status`·`error_type`·`trigger_source`), 건전성 점검 예외 시 `REQUIRES_NEW` `FAILED` 스냅샷 보존 + `HEALTH_CHECK_ALERT` 텔레그램 경보, 아침 브리핑 `BRIEFING_DAILY` 이력·재시도·05:00 `taskExecutor` 오프로드·`saveLogIsolated(REQUIRES_NEW)`, DB 근거 `ScheduledJobWatchdogService` (기본 `enabled=false` — 이력 누적 후 단계 활성화). N03 스크립트 0변경.
- **FE05 6~10차 + FE06 정리 + FD05 UI 연동 (전체 35화면 완결, FE 단위 테스트 156/156 · `tsc` · `build` · ESLint 0오류):** 모의투자(`#522..587` 목록·집계·직접 URL·일괄 정지 차단, 전체 슬롯 배지·툴팁 대비), DB 초기화·텔레그램·서버/Upbit/LLM 로그·데이터 수집·전략 관리(가짜 목 저장 제거)·관리자 4화면(Notion 부분 저장)·로그인·백테스트 6화면(죽은 새로고침 복구·스케줄러 기본값 덮어쓰기 차단·`alert/confirm` 0건) 및 `/admin/health-check` FD05 `FAILED`/출처 표시 연동 완료.

**12-16 08:40 운영 증분 배포 완료 (`f149e10a → 98e21b8d`) & FD03·FD06 Stage-C 활성화 (`compose SHA-256: 56283f2b…896a`):**
- **운영 배포 (`98e21b8d`, 2-SSH 무중단):** `LiveTradingService.detectUntrackedBalances` 결함 3건 해소(`1a44e62a`, Claude **100/100 GO** — LIVE 오픈 0건 조기 반환 제거·`DYN_PAPER` 포지션/실패 매수 배제·통합 테스트 7건), **FD06 고도화**(`6bedb1b7`·`4ae61c36`, Claude **10/10 GO** / Codex **127/127 PASS** — DB 추적 0건 외부·에어드랍 `EXCLUDED_EXTERNAL` 투명 제외·시장가 `SUBMITTED` `UNJUDGED` 보강·`/account` 경고 병기 및 `매수평균가 미확인` 안내), **FE05 5차**(`8c4e51aa`, Claude **131/131 + tsc/build GO** — `/admin/health-check`·`/settings/upbit-status` 라이트/다크 WCAG AA·오류/0원/미연결 분리·`EntryPauseNotice`·`PAPER #522..587` 마스킹), **운영 스크립트 보강**(`98e21b8d` — 미결 주문 6종 통일·활성화 스크립트 추가) 반영. (직전 `f149e10a`로 FD06 1·2차 풀스택 기배포 완료, 첫 관측에서 KRW 여유 `+25,771.56원`·실매매 코인 불일치 0건·미상장 에어드랍 `APENFT`만 확인)
- **FD03·FD06 Stage-C 활성화 (`activate_fd03_fd06_stagec_prod.ps1`):** 기존 Stage-C `f4c40a97…826e` 영구 백업(`docker-compose.prod.yml.stagec-f4c40a97`) 보존 후 `SESSION_EQUITY_SNAPSHOT_ENABLED="true"`·`ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES="APENFT"` 2줄 삽입(`+2/-0`), `backend` 단독 무빌드 재기동(`-t 90`), `/actuator/health` `UP` 및 보호 세션 `PAPER #522..587` 스냅숏 `0건` 검증 완료. 새 compose SHA `56283f2b32fb13401ebd9b620057802888870d0fac66c3cbe2e4effc7ab9896a`를 `deploy_incremental_to_prod.ps1` 기본값에 반영.
- **전향 모의 Arm B vs Arm C 아침 점검 (`08:06 KST`):** Arm B 9/9·Arm C 9/9·실거래 `LIVE #216`/`DYNAMIC #95`·모의 `103/120` 정상 `RUNNING`, G8 `deadline_late_cnt=0`·`expired_cnt=0`, 초기 ~19h 신규 진입 0건(원형 유지).

**12-15 15:13 운영 증분 배포 완료 (`e12f0879 → 451c5ccf`, Flyway V100·V101) & Next Alpha #2 드롭 확정:** **FE05 3·4차 UI**(`/performance`·`/paper-trading/history` 보호 `#522..587` 차단, `/trading/history`·`/logs`·`/logs/signal-quality`), **FD03 풀스택**(`V100__session_equity_snapshot.sql`·`SessionEquitySnapshotService` 기본 `enabled=false`·`SessionEquityCurveCard`), **FD02 풀스택**(`V101__capital_ledger_event.sql`·17개 쓰기 지점·단건 조회 API·LIVE/DYNAMIC `REAL` `자금 원장` 지연 로드 탭, 배포 즉시 자동 기록 개시)을 운영에 무중단 반영 완료(`LIVE #216`·`DYNAMIC #95`·모의 `103/120` 유지). **Next Alpha #2**(`업비트 KRW-BTC 국지적 할인 회복`, [사전등록서](KRW_BTC_DISCOUNT_PREREG_20261215.md))는 개발 구간 커버리지 `99.64%` 충족 및 2건 승률 `100%`·평균 순수익 `+1.093%`·할인 축소 중앙값 `+1.150%p`였으나 완료 거래 **2건**으로 최소 표본(`≥ 30건`) 미달(`DROP_DEV_FAILED`), 홀드아웃 미개방·튜닝 없이 드롭 확정([드롭근거](evidence/krw-btc-discount-dev-20261215.json)).

**12-15 FD02 풀스택 GO(BE 86/86 · FE 120/120) · FE05 4차(`ae53a63c`) · Next Alpha #2 검증 GO(8/8):** **FD02 1·2·3차 풀스택**(`V101__capital_ledger_event.sql` FK/CHECK 없는 실자금 불변 자금 변동 원장·`available_before_krw`·`id DESC` 인덱스·`CapitalLedgerService` 호출부 tx 합류/`ThreadLocal` 스코프/`PHANTOM_SELL_CREDIT` 포함 9종·호출처 17곳 전수 연결·`CapitalLedgerController` 단건 조회 API, Claude **86/86 GO** + `SessionCapitalLedgerCard` LIVE/DYNAMIC `REAL` 전용 '자금 원장' 지연 로드 탭·9종 필터/커서 페이지네이션/`queryEpochRef` 경합 방어, Claude **120/120 + tsc/build GO**), **FE05 4차**(`/paper-trading/history` 보호 `#522..587` 차단·`/logs`·`/logs/signal-quality` 정비, Codex **114/114 + 브라우저 14/14 PASS**, 커밋 `ae53a63c`), **Next Alpha #2**(`scripts/krw_btc_discount_study/` 수집·평가·합성 8테스트, Claude **8/8 GO**, [사전등록서](KRW_BTC_DISCOUNT_PREREG_20261215.md)) 완료.

**12-15 FD03 풀스택 완료 (로컬 검증 GO · 미배포) & Next Alpha #2 사전등록 봉인:** **FD03 1차 백엔드**(`V100__session_equity_snapshot.sql`·`PoolLossGuard.valueHoldings` 추출·`SessionEquitySnapshotService` 읽기전용 수집기/V81 레거시 CLOSED 거짓양성 차단/보호 `PAPER #522..587` 수집 제외·단건 API 403, Claude **110/110 GO** — `DeletionGuardTest` 31·`EngineParityTest` 29·`SessionEquitySnapshotServiceTest` 10 포함), **FE05 3차 + FD03 2차 UI**(`/performance` 모의 성과 호출 0건 차단·`/trading/history` 정비·`SessionEquityCurveCard` 3개 세션 상세 연결·미판정 선 끊김·`#522..587` 요청 0건, Codex **109/109 PASS**) 완료. **Next Alpha #2**(`업비트 KRW-BTC 국지적 할인 회복`) 사전등록 봉인 완료([사전등록서](KRW_BTC_DISCOUNT_PREREG_20261215.md)). 차기: **FD02 1차**(`V101__capital_ledger_event.sql` 실자금 append-only 자금 변동 원장) 구현 + FE05 4차.

**12-15 14:05 운영 증분 배포 완료 (`f3e03cb8 → e12f0879`, Flyway V99):** FD04 3·4차(`LIVE_EMERGENCY` 승격 4경로·15분 쿨다운·텔레그램 로즈 배지, 2-SSH 배포 스크립트·`BACKEND_PID1=java`), **FD01 풀스택**(실자금 신규 진입 일시중지 `V99__entry_pause_state.sql`·`EntryPauseService`·달력월 손실 한도 기본 `0` 비활성·배너/읽기전용 안내, Claude 96/96 GO), **FD15 1·2차 UI**(전략 코드분류/DB활성/허용주기 명확화), `/paper-trading` 전향 실험 요약 스트립·판단 기록 차단/사이징 배지, **FE05 1·2차**(대시보드·`/trading/risk`·`/account` 라이트/다크 WCAG AA·`RISK_CONFIG_MISMATCH` 배너·0원/오류 분리, Codex 97/97 PASS)를 운영에 무중단 반영 완료(`LIVE #216`·`DYNAMIC #95`·모의 `103/120` 유지). Next Alpha #1(`funding-basis` 24h 현물 매수)은 개발 구간 Net PF `1.01`·Sharpe `0.06`으로 홀드아웃 미개방 드롭 확정. [드롭근거](evidence/funding-basis-dev-20261215.json)

**12-15 H1 `F1+F2 × VolTarget` 256조합 정식 검증 완료·FD04/API/4엔진 UI 완성:** 24/7 정식 배치(`#114..#121`, 8 Job 256조합) 전부 완료 — 거래수 100% 일치(Look-ahead Zero: IN `664/164`, OOU `538/90`), `VT 2.5%`/`3.0%` 모두 IN·OOU 위험조정 성과 동시 개선(`VT 2.5%` IN BT MDD `-12.77%→-8.64%`·Calmar `0.43→0.53`·PF `1.21→1.27`, IN WF OOS `-0.54%→+0.21%`·`gate_elig 2→5/32`, OOU BT `-7.26%→-2.72%`·MDD `-15.48%→-7.99%`; `VT 3.0%` IN BT `+5.51%`·Calmar `0.56`·PF `1.28`). 단 `strict_pass 0/32`로 소액 실전 보류, 방어 목적 `VT 2.5%` 전향 모의 Arm C 9세션 부속 사전등록 완료. 백엔드 FD04 `DYN_EMERGENCY` 승격(5개 경보 경로·재시도·큐 드레인 45초) + `BacktestService` `configJson`·`DynamicSessionController` `strategyParams` 노출(Claude 36/36 GO) + 4엔진(백테스트·WF·모의·LIVE·DYNAMIC) 필터/VT UI 및 배지·필터 완성(Codex 51/51 GO). [VT정식검증](evidence/h1-f1f2-vt-validation-20261215.txt) · [ArmC사전등록](F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)

**12-15 운영 7d781b7ad 배포·전향 A/B 9쌍 착수:** 4엔진 옵트인 진입 품질 필터(`EntryFilterGate` F1 BTC 480H/168H 약세 차단+2분 최신성 검사·F2 24h 수익률·F3 거래량, `EntryFilterValidation` 분리, `EngineParityTest` 28/28, FE UI 포함) 및 H4 기각(`H4_SQUEEZE_BREAKOUT` `LEGACY_HIDDEN`+`DEPRECATED`) 운영 반영 완료. 12-14~15 대규모 H1 검증 결과(트레일링·보유시간·SL3%·H4 스퀴즈·D1 크로스섹셔널·H1 단기 역추세 전부 기각, `F1+F2 3.0%`만 기존 8코인 BT +5.49%·PF 1.21 및 미열람 8코인 WF OOS +3.00%·기대값 +1.204% 통과)에 따라 `T0=2026-12-15 08:29 KST` 기준 9쌍 전향 모의투자 A/B(`#607..615 ON` vs `#616..624 OFF`, 3.0% 고정, 실거래 `#216/#95` 무영향) 착수 및 비교 리포트 정상 확인. [사전등록](F1F2_FORWARD_AB_PREREG_20261215.md) · [야간강건성](evidence/overnight-f1f2-robustness-20261215.txt) · [3차필터](evidence/h1-entry-filter-exp3-20261214.txt)

**12-14 H1 청산·진입·신규 알파 체계적 검증:** M15 9전략 전패 대비 H1 우위 확정 후 M15 모의 18세션(`#589..606`) 정리. 옵트인 이익 트레일링(`c744a1058`, WF 게이트 `_exitOverrides` 분리) 및 청산 레버(48h/72h/무제한/SL3%) 실험에서 v6 기본(`24h/SL 5%`) 우위 확인, 6축 진입 손실 진단으로 `F1+F2` 도출. `H4_SQUEEZE_BREAKOUT`(BT -16.62%·WF 0/8)·D1 크로스섹셔널(-37.95%)·H1 단기 역추세(4군 전패) 사전 실증 기각. [M15vsH1](evidence/m15-vs-h1-v6-20261214.txt) · [청산2차](evidence/h1-exit-lever-exp2-20261214.txt) · [진입진단](evidence/h1-entry-loss-diagnosis-20261214.txt) · [H4](evidence/h4-squeeze-validation-20261214.txt) · [D1](evidence/d1-cross-sectional-momentum-20261214.txt) · [역추세](evidence/h1-mean-reversion-prestudy-20261214.txt)

12-07 Codex 16:20: 유한읽기16:15 정상종료63/오류0·95상시감시/임대유지.첫16시봉 평가5/원장5·전부HOLD/신규주문0 확인.입력제외 STABLE이력74<100·WLFI/BSV결측과분리,12칸41줄검증·추가제어/빌드0. [결과](evidence/postdeploy95-result-20261207/README.md)

12-07 Codex: 사용자 명시승인으로94정지/잔여0·95 REAL1만원/H1 생성,581994e6/BE60c5da7d backend재기동·V97/평가원장활성 인수·95시작1회 완료.15:39:59 주보조/임대정상·203/95 RUNNING·신규주문0,옛94비용/기록·누적50000 유지.신규감시 관련69통과·기존전체2140/실패0/skip167연결,최초renewCount null 판정오류는재기동 없이 회복. [결과](evidence/evaluation-deploy-20261207/DEPLOYED.md)

12-07 Codex: 원장 연결709cfd4d 전체2121/실패0/skip167·LF jar81c85ff4, 보호 패치 통합73통과·C1 원문34연결/미배포. [실제 결과](evidence/evaluation-full-r7-20261207/RESULT.md) · [승계 자료](evidence/maintenance-history-read-20261207/README.md)

**12-07 Claude 12칸 집계·읽기 연결 제출(운영0, 검토 대기):** 새 사본 segments v3(scan_read12: 전체 제품SHA→계약, 709/14c 동일 12칸·bf2514f5a 11칸, 미지SHA·핀/해시 불일치 미수집, 원장차단 HOLD/DB오류와 분리·혼합 시 11칸 미수집)·read12(전체SHA 선택, 파서/control 해시 SSH 전 확인). 16/16·관련131/131·과거5원천 v2 바이트동일. [제출](evidence/claude-scan12-integration-20261207/README.md)

**12-04 저녁 총괄개입:** 운영19:10 임대538실패0·주보조생존/새주문보유미결0·주말관측생존. 개발C1반복실패직접수정·기본20/통합10통과,core e685b234 push/체크포인트고정. 구세션문맥재편집은보존·복원후fresh-session전환,운영반영0. [근거](evidence/weekend-status-20261204-1852/README.md)

**12-04 Codex 핵심C1 후보:** 이전실행당1회 승인소비 부품을직접구현·17/17,12동시경쟁1성공·나머지거절/시각표기중복·확인중만료차단. 전체승계연결전/운영0. [코드·검증·한계](evidence/maintenance-claim-candidate-20261204/README.md)

**12-04 Codex watched_defect 직접보완:** Claude 독립5시험 수용·직접재현,추가6반례는v2 키존재판정2곳수정. 새4+실제파서/손상3+관련131통과·과거5원천출력동일/운영호출0·재빌드불필요. [결과](evidence/watched-defect-review-20261204/README.md)

**12-04 주말 작업 준비:** Codex70/Claude30 역할별 큐·월07:30인계 작성,읽기후속9시험통과·16:21서버PID2712332기동/16:23대기생존확인. 토08:40인수→월08:10예정·운영제어0,임대223실패0/새주문보유0. 개발자동재개는Orca실패로미등록이며실제서버관측과구분. [결과·지시](evidence/weekend-20261204/RESULT.md)

**12-04 Claude 집계보완 독립검토 제출(운영0, 검토 대기):** segments_checked.py 두 조건(결함키·사유, unknown_tokens) 검토. 실제 scan11 출력11모양은 새 거절 미해당·정상행 r9동일, 손상조합363개 중 확정은 '없음/빈값+COMPLETE'뿐 → 범위내 추가반례 없음·수정제안 없음. 범위밖: 거짓값 watched_defect 무시(r9부터 동일, 파서 미생성) 관찰만. 5/5. [제출](evidence/claude-checked-review-20261204/README.md)

**12-04 Codex 후속 검토·직접 수정:** 제출57개 작업/블롭 일치·직접집계33/진입점12/phase28 통과. 미해석토큰·결함키2반례는Codex 별도사본 수정,최종5+131/과거5원천출력동일. 감시전체추가재현은180초미완료로분리,15:54 임대169실패0·주보조생존/새주문보유미결0·운영변경없음. [검토](evidence/review-ops-next-20261204/REVIEW.md)

**12-04 Claude 운영 후속 제출(운영0, 검토 대기):** ①집계r9: 실제 11칸 scan-read11(14:51)·14:50/14:58 읽기를 12-04 원천목록에 연결, 새 모양 scan_read11(파서해시·11칸·건수 검증, 잘림/결측 전파). 현컨테이너 로그창 33회차 HOLD8/SELL0/관문7칸0/캔들부족33/미갱신223, 하루는 부분합 미확정, 전체회차·BUY·평가분모 미확정. 과거5칸 6칸 미수집 표시, r8 중복행 결측 이중계산 수정, 과거원천 출력 바이트동일. 33/33 ②read11 실제파일 python -I 진입점 12/12(원문 SSH전 control 실패, 검토 진입점 해시·HEAD·인자 거절, SSH 대역 차단) ③러너 phase: 운영 ADMITTING 모양=부여 뒤 1초 대기 중 Ctrl+C/SIGHUP/SIGTERM/SIGKILL과 일치, phase기록실패·출력실패와 구분. 후보r11(cont_runner만, 핀a0483906): 중단기록 runner-exit·OBSERVING 뒤 안내(실패 무해), 14/14·기존334/334. 적용은 핀변경+전환상한 뒤 승계경로 결정 필요. [결과](evidence/claude-ops-next-20261204/README.md)

**12-04 14:51 후속 검토 수용:** e1015f41 체크섬40 작업/블롭 일치, 기존4반례 해소·관련시험 재현. 집계r8/검사기r10/11칸파서 수용; read11 모듈경로 결함은 별도 해시고정 진입점으로 보완해 실제33줄/11칸 정상수집.14:50 임대유효47·실패0/주보조생존·새주문보유미결0,WLFI 입력경보 유지·재빌드불필요. [검토](evidence/review-r7-followup-20261204/REVIEW.md)

**12-04 Claude r7 최소 후속 제출(운영0, 검토 대기):** ①집계r8: 로그창 min/max→유효창 실제 합집합(접촉·중첩은 연속, 1초 공백도 공백, 역전·누락/형식불명 창 구분), 20분 공백 probe '일치'→미확정(부분합 유지), 신규17/17·r7전 15실패2오류, 완전원천 바이트동일 ②검사기r10: 부여파일 5칸·타입·정책값(DYNAMIC:94·TTL90·first_grant·boot=감시설정) 확정시만 근거→아니면 GRANT_EVIDENCE_INVALID, phase≠OBSERVING이면 별도 상태. 신규16/16·r9시뮬4/4, 옛 합성 부여6건 기대변경. 운영 ADMITTING은 원문상 신호종료(except Exception만)로 남을 수 있음—문서만 ③read11+scan11: 제품 11칸 정확명·정상0/누락/null/형식/중복/한줄잘림 구분 18/18, 서버실행·HEAD고정 bf2514f5a 확인은 Codex. [제출](evidence/claude-r7-followup-20261204/README.md)

**12-04 Codex 운영 반영:** bf2514f5a backend f6ef5ba9/14:16:51 기동,인증GET6·실제r9사전34통과.새주문보유미결0/한도FEcron유지.94는사용자1회전환전무임대,읽기관측내일08:40까지시작. [결과](evidence/input-integrity-deploy-20261204/RESULT.md)

**12-04 Claude 집계r7·r9 전환 인계 제출(운영0, 검토 대기):** ①집계r7: 스캔지표 `or 0` 제거—누락·null·형식오류·중복시각·시각불명행·구역결측을 미확정/미수집으로(r6 반례 '일치'·회차0 재현→r7 24/24), 완전원천 출력 바이트동일, r5시험 31/32(합성문서 EMA200차단 누락 1건 의도변경). read.py가 제품 스캔 11칸 중 6칸 미수집 확인(0 아님, 출력 불변). [제출](evidence/claude-cause-r7-20261204/README.md) ②r9 실패·보류 상태별 인계표+파일전용 검사기(읽기만): 합성28/28+r9시뮬레이터4/4 이상0. 실제 r9 파일 미관측. [제출](evidence/transition-recovery-r9-20261204/README.md)

**12-04 Claude monitor-r9 계획 전환 로컬 구현 제출(운영0, 검토 대기):** 원점adopt→handover1→transition1만 허용(상한2, transition출신 재전환 거절, handover.py 바이트동일). 체인 의미검증(인계기록·승인사본·표지본문·소비기록·감시사양 상호대조), /proc 확정부재만, 새 차단파일은 개수 일반화 없이 사유·시각 연결. 총괄 반례3 수정전 모형 잘못수용 재현→r9 실제러너 거절. 신규58+기존감시276+기록4=338통과. 새핀`4f65e9b2`, 실제 HOLD뒤 바이트확정·배포는 총괄. [제출](evidence/transition-r9-20261203/README.md)

**12-03 Claude 집계r6·감시전환 설계 제출(운영0, 검토 대기):** ①집계r6: 필수구역4(decisions/new_orders/blocks/after_user_grant) 누락·null·형식·중복키→미수집(0 아님), 차감·대조 제외, 범위끝시각 결측은 명시실패. 반례3 고정, 신규16+r5시험32 통과, r5·확장 출력 바이트동일 ②handover출신 감시의 계획배포 전환: 권고A(승인1=고리1, 원점까지 바이트 재검증, 상한3, O_EXCL·실패시 영구소비→B), 모형18/18·판정43행, r8a 기본거절 실제코드 확인. 구현0. [집계r6](evidence/claude-cause-r6-20261203/README.md) · [전환설계](evidence/transition-design-20261203/DESIGN.md)

**12-03 16시 최종검증/집계보완:** 통합bf2514f5a 전체2066/실패0·LFjarb291fc79·클래스변경11추가3예상일치/운영미반영。r5직접32성공·누락227행보완/임대입증20223.453초·보존로그fallback활성→실패→WS재개확인/원문🔴유지。16:02운영b2감시유효305실패0/새주문보유0。 [빌드](evidence/input-integrity-final-20261203/RESULT.md) · [원천·Claude후속](evidence/review-cause-r5-20261203/REVIEW.md)

**12-03 Claude 원천연결 r5 제출(운영0, 검토 대기):** counts-and-lease·details·input-sl 연결. 임대입증9,151→13,066초(새12:48:57~13:00:37·13:20:14~14:16:23, r2행은12:48부터라10:49~12:48 미입증). #94 당일HOLD122/SELL1/BUY0·인수뒤HOLD8(로그8 일치)·새주문행0. N03 00:01 timeout 전후표본 실자금보유0→손절대상없음, 🔴유지. 시험32/32·r4사본41통과. [제출](evidence/claude-cause-r5-20261203/README.md)

**12-03 15:32 생성보호/진단 통합수용:** 후보bf2514f5a·제출13체크섬/patch3일치·총괄직접91/91성공/skip0·전후소스불변,서버호출0.현재세션유지·진단단독즉시재기동없음/차기전체검증·감시인수조건정리. [직접결과](evidence/integration-input-20261203/REVIEW.md)

**12-03 Claude 최소안A 후보 제출(운영0, 검토 대기):** 신규 LIVE·DYNAMIC REAL 생성에서 최상위 strategyParams 서버키5개(bid/ask·coinPair·timeframe·sessionStartedAt) 있으면 값무관 거절(키이름만, 동기화·배정·저장 전). 후보`b8957b9a`(실패근거`b7abcc51`: b2da889c에서 13/18실패)→18/18+직접영향47통과. PAPER·기존세션·지문 불변, 기존 고정값·출처혼용은 미해결. 87f9aaad와 별도. [제출](evidence/reserved-input-guard-20261203/README.md)

**12-03 14:25 입력/손절실측:** 읽기2회·기동후로그선택필드만회수.94최신평가HOLD7/WLFI차단1·WLFI과거결측4시각확인/기존거래소부재조회로그일치.손절보호기존22성공XML해시확인·새회귀/빌드0·운영변경0,차기통합배포조건정리. [결과](evidence/input-sl-review-20261203/README.md)

**12-03 Claude 후속 제출(운영0, 검토 대기):** ①r4 미추적원천4+13:06읽기 원본추적(`e03cc398`), 독립사본 무소켓 재현 5/5·출력 바이트일치, 이전커밋 대조실패 ②생성요청 bid/ask가 LIVE·DYNAMIC 저장·평가까지 도달, LIVE 호가실패시 저장고정값 사용(근사 아님) 7/7×2 시험만`0a6fbedd`, 최소안=신규생성 서버전용키 거절 ③87f9aaad 제자리변경 없음·한계 계약명시, 코드변경0. [제출](evidence/claude-repro-20261203/README.md)

**12-03 14:16 Codex 실제진단:** 보고·장부해시일치회수,오늘BUY/신규주문0·보유없는SELL2/인수뒤94 HOLD8,임대JSONL성공기록회수.10시N03🔴는손절시세보완REST timeout1로원문유지,현재healthUP/WS연결과과거영향분리.운영변경0. [근거·Claude입력](evidence/postlaunch-diagnosis-20261203/README.md)

**12-03 Claude 운용 후속 제출(운영0, 검토 대기):** ①집계r4 실제구간(08:19~10:49·13:20~13:22 임대입증, 13:01/13:10 계획재생성2, #94 같은실행승계·새주문0)19+22통과 ②캔들부족 원인3분리 로그후보`87f9aaad` 26통과·미반영 ③호가전략 실자금신규제외후보·BREAKOUT_ICHIMOKU 동일주장 반례(62/4123) 7통과, 코드변경0 ④CLI OBSERVING 1회안내 후보(r8a사본·핀d2d37f86) 5+196통과. [제출](evidence/claude-postlaunch-20261203/README.md)

**12-03 운용 후속 지시:** 실제감시·체결/정산은Codex,Claude는원인집계/입력진단/전략검토로진행.운영규칙·한도유지,후보는분리. [오늘 업무](evidence/post-launch-order-20261203/TODAY.md)

**12-03 13:21 승계 인수:** 사용자직접실행으로OBSERVING·주/보조생존·임대최초부여/갱신2실패0.추가주문보유0·한도유지,Codex읽기만/재전송0. [실제결과](evidence/handover-user-execution-20261203/README.md)

**12-03 13:10 운영 반영·기동 인수:** b2/efec83a5·핀2aa3670e·인증GET6/승계사전25통과.원본r3호환117/117·과거파일불변,FE/cron/한도유지.94무임대/사용자직접인수1회남음. [실제결과·지연원인](evidence/handover-legacy-r3-20261203/README.md)

**12-03 10:54 backend 서버 이미지 빌드:** 검증jar 재사용·Docker rc0/efec83a5·기반과jar일치. 운영교체/재기동/임대0,기존r3유지. [실제결과](evidence/execguard-stage-20261203/README.md)

**12-03 r7 개발수용:** 제출57/소스10해시일치·총괄직접109건통과.10:48실제r3유효/갱신280실패0·추가주문보유0,운영변경0. D6준비로진행/기존b2검증재사용. [수용·다음](evidence/review-handover-r7-20261203/REVIEW.md)

**12-03 Claude 계획배포 인계 r7 제출(운영0, 검토 대기):** monitor-r6 사본 r7에 러너 handover 모드·handover.py(실제 파일/DB/임대/proc 엄격판정·O_EXCL 인계/승인 소비표지·최초부여직전 재확인). 감시기는 adopt 그대로+인계사양. 총괄반례3 모형 잘못수용→r7 거절, 새78+기존198+r6기록실패4=280/280. 새핀`2b3d34d1…`·빈템플릿3, 운영등록·배포0. [제출](evidence/handover-r7-20261203/README.md)

**12-03 인계 설계 검토:** 제출8/8·기존34시험 직접 통과, 불명 상태/실행시각 충돌/bool 건수 추가3반례 발견. 최소 1회·무보유 handover r7 구현 지시, b2 최종검증 재사용·운영변경0. [판정·다음 지시](evidence/review-handover-gap-20261203/REVIEW.md)

**12-03 Claude 계획배포 인계 제출(운영0, 검토 대기):** 현행 r6로 r3 생존·계획재기동 HOLD(boot먼저=LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED/핀먼저=PIN_CHANGED) 뒤 adopt·takeover·start 모두 거절 반례4/4(잠금·표지 해시 불변, POST0; Ctrl+C 러너는 루트 final/error 없어 predecessor_closed도 실패). 새 handover 모드 판정 설계·모형30/30(계획 HOLD 사유 4종만, 무보유만, 기존 RUN-LOCK/BLOCKED/ADOPT 보존+O_EXCL 인계·승인 표지, 동시2회 1회만), 미구현·제품/운영변경0. 정책결정 D1~D6 남음. [제출](evidence/handover-gap-20261203/README.md)

**12-03 09:50 b2 최종 검증 완료:** 전체2,043/성공1,896·실패/오류0·skip147, NET 외부차단0. LFjar1회 a8214eb1/JARN933·변경16/추가6 모두 변경소스 클래스. 총괄r6 기록실패 보호4+27+84+87 통과·핀362고정/미배포. 현재r3 유효·갱신173·실패0·추가주문보유0/서버읽기관측374380 진행. [결과·후속](evidence/execguard-final-20261203/RESULT.md)

**12-03 Claude adopt-r5 제출(운영0, 검토 대기):** 제품`b2da889c` 유지·Java/FE 변경0. 감시 새사본adopt-r5(핀`31ad2cab…`, ed9e3632 대체): 기대값 있는 제어의 다른409·코드없는/손상503도 무임대HOLD(CONFLICT/UNAVAILABLE_UNCONFIRMED)·후속POST0, 정확한 EXECUTION_CHANGED/CHECK_UNAVAILABLE 구분·상태/코드 보존·본문원문0. 응답불명 정책 유지(종료면 추가0·같은실행RUNNING만 비상1·새실행/DB불명 HOLD). test_expected 27/27, r4원본엔 13 FAIL. 집계r3 표에 대상·로그시각·원천파일/줄·'이 원천에서 확인된 대상만', 범위미제공은 미수집(C1~C9 9/9·test_cause 22/22). r3운영감시·r4원문 불변. [제출](evidence/claude-execcheck-r5-20261203/README.md)

**12-03 08:41 후보 검토:**근거61/61·감시직접21통과,b2 PG503/H2차이개발수용/미배포. 모든409/503 HOLD·집계표원천범위만후속,응답불명시동일실행비상1회유지. FE차이0→재빌드0.현재r3임대유효/갱신42·실패0/추가주문보유0,유한읽기관측08:40정상종료192·오류0. [검토·후속](evidence/review-execcheck-20261203/REVIEW.md)

**12-03 Claude 기대실행 확인 대기실패·감시기 연결 제출(운영0, 검토 대기):** 제품후보`b2da889c`(ee972e9d위): 기대값 확인의 PG 잠금대기/확인읽기 실패만 503 EXECUTION_CHECK_UNAVAILABLE(고정문구·원문미반출), 수정전 500을 빨간단계로 보존→새PG5/5·기존PG7/7·H2 6/6. 감시 새사본adopt-r4(핀`ed9e3632…`, PRODUCT=b2da889c): adopt 자동stop/비상에만 등록 started_at_kst 원문 %인코딩 전달·POST직전 DB확인 유지, 409 EXECUTION_CHANGED/400/503→무임대HOLD·후속POST0, 다른409·응답불명은 종전경로(stop재전송0). 새경계21/21·기존84+87·변이10/10. 집계r2 파일경계7/7(5종 분리·tail UNKNOWN 미수집), 12-02표 BLEND단독표시는 결정점. 실행 중 r3감시(a1d5895c)·운영핀 불변. [제출](evidence/claude-execcheck-20261203/README.md)

**12-03 08:24 사용자94감시실행 확인:**08:19최초임대/OBSERVING,Ctrl+C러너만종료·주감시282399/보조282703생존,lease유효·갱신9·실패0.새매수가능상태/추가주문보유0·203RUNNING0·한도기동불변,Codex는읽기만. [실제결과](evidence/adopt-user-execution-20261203/README.md)

**12-03 08:00 야간 회수·제출검토:**184표본UP/읽기오류0·기동/한도불변/추가주문보유0,94무임대차단.22시원문⚪유지·캔들5종/4043,BLEND결측3개는재조회당시거래소에도없음/회복미관측.ee972개발방향수용/미배포·집계r2직접22통과/채택,제출23개중Git변환15개원문보충/현재23일치. [검토·후속](evidence/review-claude-night-20261203/REVIEW.md)

**12-02 Claude 야간 지시 §0~§2 제출(운영0, 검토 대기):** §0 BLEND는 감시목록 통과→H1 입력검사 빈목록→그 코인만 평가 제외(strategy_log 없음, HOLD 아님, `캔들부족` 칸에 섞임). 6h 넘은 결측은 프로세스당 1회만 재조회·점검 밖 무체결은 계속 결측, 원인 미확정·최소읽기3 제안. §1 후보`ee972e9d`(43e13c76 위 독립가지): expectedStartedAt 정지/비상정지, 세션별 권고잠금을 시작·복구재시작과 공유(행FOR UPDATE는 REQUIRES_NEW 자기교착으로 기각), 잠금 없는 중간본 반례(자동정지가 새 실행 정지) 실측→PG7/7·H2 5/5·인접197·삭제보호PG8. §2 #203/#94 단계표, 집계기 원본이 임대차단을 기타로 분류→별도사본r2 22/22. [인계](evidence/claude-night-20261203/README.md)

**12-02 16:40 운영반영·야간준비 완료:**43e13c76/FE0eb3f975·기존BE f4ab5abf/핀a1d5895c·16:32기동,인증GET6·5만원/V96/cron유지. BLEND:H1결측3 입력경보OPEN보존/전략실패로안셈. 서버읽기관측3970272 실제실행→08:40/22:14보고장부보존,구관측검증종료.94새등록18조건통과·준비만/임대부여·주문0. [결과·야간지시](evidence/ui-adopt-rollout-20261202/RESULT.md)

**12-02 adopt-r3 총괄 수용:** 제출43/43 작업·블롭 일치/기존정지대기재현1·새경계14 직접통과. UI43최종build재사용·backend불변,PRODUCT상수만맞춘 결합패키지핀a1d5895c 고정/운영미반영.15:23실제203/94RUNNING·새주문/보유0·94무임대/읽기관측50·실패0. [수용](evidence/review-adopt-r3-20261202/REVIEW.md)

**12-02 Claude adopt-r3 제어 POST 직전 실행 확인 제출(운영0, 검토 대기):** 총괄 반례(정지 확인 대기 뒤 새 실행 비상정지)를 복사 직후 그대로 FAIL로 고정→수정 후 OK(stop1·비상0·보류). `pair_monitor` 변경(선택 guard: stop/emergency POST 각각 직전 확인, ControlHold는 fallback catch-all이 삼키지 않음)·cont_monitor가 adopt의 주감시/fallback/보조감시에 명시 전달, CANCEL·start/takeover 불변. 새 경계14(거절 시 새 실행 stop/비상0·HOLD, 같은 실행 정지·비상 대조군 유지)·test_adopt 84/84·기존87/87·변이8/8. 새 핀`d57aa6b1…`(3b5977e6 대체). 읽기/POST 경합은 서버 잠금 비교 API 설계만. [제출](evidence/adopt-exec-guard-20261202/README.md)

**12-02 adopt-r2 총괄 검토:** 근거57/57·기존 Python반례4/4 해소,UI43e13c76 모순/시계보완·최종build1회rc0 수용. 정지 확인 대기 중 새 실행에 비상정지를 보내는 반례1건 재현,감시 운영반영보류·최소 후속지정.14:56실제203/94 RUNNING·새주문/보유0·무임대차단/읽기관측44·실패0,운영변경0. [검토](evidence/review-adopt-r2-20261202/REVIEW.md)

**12-02 Claude adopt 경계 F1~F3 보완 제출(운영0, 검토 대기):** 감시 adopt-r2(새 사본, 바뀐 원문은 cont_monitor·cont_runner뿐)와 UI `43e13c76`(d73ea7e1 위). 자동/비상 정지·fallback·보조 감시 직전 인수 실행(DYNAMIC94·started_epoch) 재확인(다름/확인 불가=무임대 보류, 실행 변경이 CAP stale 등보다 우선, CANCEL만 기존 정지), sh -c 래퍼만 조상 제외·권한 오류는 거절, 임대 GET은 48f44109 형태·정책값·94 단일 행만 통과. 총괄 반례 4/4·UI 3/3 해소, test_adopt 70/70·기존 87 통과·변이10/10, e2e 19/19(새 4건은 이전 코드에서 4/4 실패). 새 핀`3b5977e6…`→설정 핀·backend 재기동·새 boot 인수 필요. [제출](evidence/adopt-boundary-20261202/README.md)

**12-02 14:16 총괄 검토:** 제출65체크섬일치/추가반례4와UI모순3확인으로adopt/UI운영수용보류,F1~F3최소보완지정.404세건Catchup/task-1 ERROR→SignalQuality WARN→완료를고정구간읽기1회로확인/DB0.14:10양세션RUNNING·신규주문/보유0·무임대차단/기동한도불변. [검토](evidence/review-adopt-ui-20261202/REVIEW.md)

**12-02 Claude 마켓404 출처 정적 추적(운영0, 제품변경0):** 48f44109 기준 기동 24~27초 뒤 BLAST/BONK/STORJ 각1 ERROR는 SignalQualityService 기동 Catchup의 과거 strategy_log 미평가 행 평가(fetchClosePrice→getCandles, 404 마켓 프로세스당1회)와 일치. 거래·감시·감시목록 경로 아님. 확정 읽기1회와 보완 A/B/C 제안, 상장 상태 추정0. [조사](evidence/market404-source-20261202/README.md)

**12-02 Claude 화면 임대 상태 후보 제출(운영0, 미push):** `d73ea7e1`(48f44109 위 프런트9파일) LIVE/DYNAMIC 상세에 GET 임대 상태 줄—무임대 차단·마지막 확인 유효·조회실패/오래된 자료 미확인·설정무효 전체차단·비회원·PAPER 구분, 남은시간 연장0·POST0. 임대 e2e15/15·직접67/67·tsc0. 모의이력1280 표넘침은 기점도 간헐 재현(무관). [제출](evidence/dynamic94-manual-restart-20261202/UI_LEASE_RESULT.md)

**12-02 Claude 수동RUNNING 인수 adopt-r1 제출(운영0, 검토 대기):** 기존start/takeover로 현재94 인수 불가를 반례5/5(기점·새사본 동일)로 고정. 새 adopt 모드는 사전등록 해시·실제 시작/핀/boot/주문ID 대조, 무보유·무미결만, 제어POST0, 실패 시 무임대 보류. 실제 main→감시기→보조감시→keeper 대역40/40·기존82건 통과·변이14/14 검출. 새 핀`2ecca985…`→설정 핀 변경·backend 재기동·새 boot 인수 필요. [제출](evidence/dynamic94-manual-restart-20261202/ADOPT_RESULT.md)

**12-02 12:46 사용자94시작 후 확인:**94 RUNNING/시작12:42:47·신규주문/보유0,임대valid=false·감시run-once/pid없어새매수차단.203/한도/핀불변·읽기관측유지. 기존start/takeover는현재조건에부적합,수동시작세션 인수와UI임대상태를새Claude지시로작성. 운영제어0. [근거](evidence/dynamic94-manual-restart-20261202/README.md)

**12-02 11:24 실제 반영 확인:** 검증된48f44109/BE f4ab5abf·FE43a1daa1 11:12기동·재시작0,임대94만/무임대·한도/cron/V96 유지. 인증GET6통과(기존BLAST/BONK/STORJ404각1경고 유지). 새 읽기관측3799800→내일08시,203 RUNNING0/94 STOPPED0·실매매제어0. 서버근거42/42 원문·로컬소스 대조. [결과](evidence/review-runner-lease-20261202/RESULT.md)

**12-02 Codex 최종 검증:** 중단된 Claude 미커밋53항목을 인수, 감시 직접79건·시작 승인 전 반례3건 보완/통과. GRID 변경7개에 백테스트v5 구분48f44109: 전체2025=1890성공/skip135/실패0·외부차단0,LFjar146cf773/JARMb9bb53b4/JARN927·FEbuild 성공. 운영 반영 전,읽기 관측 내일08시까지 실제 시작/94 STOPPED 유지. [검토](evidence/review-runner-lease-20261202/REVIEW.md)

**12-02 Claude 러너 임대 연결·인수 보류·출처 고정 제출(운영0, 검토 대기):** 단일 통합 `434aba54`(db064fbd 위 1커밋: parse Long 범위 초과→CONFIG_INVALID, compose 임대 env 4줄, 직접 시험 4/4·lease H2 9/9) · 감시 사본 러너 lease 필수·동일 전달·최초 부여 POST 확인 뒤 start1회, 인수 실패·승인 전 문제·기동/핀 변경(우회 경로 포함)은 정지0 무임대 보류·차단(반례 수정 전 23실패→25/25, 기존34/13/7 통과) · review-pin `c6ae0074…`=정책 manifest 바이트 해시, 배포 뒤 값은 빈 인수 템플릿. 전체 회귀·jar·FE build 미실행. [제출](evidence/claude-runner-lease-20261202/README.md)

**12-02 통합 총괄 검토:** 근거70/70 일치, HISTORY/제품 lease 방향 수용. 실제 runner lease 미전달·인수 불확실성 자동 청산·설정 ID 범위 보완 지정. 09:34 읽기1회/203 RUNNING 주문0·94 STOPPED 보유0/관측17표본 경보0. 배포·재기동0. [판정·후속](evidence/review-lease-integration-20261202/REVIEW.md)

**12-02 Claude 감시 보호·통합 제출(운영0, 검토 대기):** HISTORY_SQL NULL 안전 종결 목록(격리V96 새 1묶음 12/12, 수정 전 잘못된 상태 6건 통과) · 제품 lease `edfbc512`(메모리·기동 UUID·단조 TTL90, ①-5/④-0 판정, 회원만 지문 `entry.supervisionLease`, H2 7/7·격리PG 실제 예약 경로12/12, 제품 결함 1건 `make_interval`→DB 시각 파라미터) · 감시 사본 임대 갱신(건강할 때만·자동 수용0·실패 정지0, 13/13·기존34/34·7/7) · 통합 `db064fbd`(5후보 블롭27/27 일치, 단독GRID 특성 시험화·지문 고정은 GRID 한 줄 차이로 증명, backend 20클래스·GRID48/48·FE tsc0·화면48/48). 원격 후보 가지 push. 전체 회귀·jar·FE build 미실행. [제출](evidence/claude-lease-integration-20261202/README.md)

**12-02 후속 총괄 검토:** 근거55/55 작업/블롭 일치, R1/R4·복합GRID/STRICT 개발 수용. 후보 내 의도적 실패 회귀 확인, HISTORY NULL/제품lease·통합 후속 지정. 08:57 서버 읽기1회/#203 RUNNING 주문0/#94 STOPPED 보유0/아침관측 생존·운영변경0. [검토·다음 지시](evidence/review-claude-followup-20261202/REVIEW.md)

**12-02 Claude 후속 제출(운영0, 검토 대기):** R1 자정 대조 새 사본(조용하지 않으면 전체 보류, 수정 전 5/7 실패→7/7, 일시 구간 정지0·외부 잔량 정지1) · R2 재부팅 공백 lease 설계+모형20/20, HISTORY_SQL 격리V96 1묶음(NULL 포지션 상태·목록 밖 주문 상태 미결0 통과 결함후보2) · R3 실제 CMI_V2 GRID 영향 재현1de7de28(200시드 27분기, 24건은 최종HOLD 투표가 레벨 점유)+성분 무상태 후보56af1fe6(분기0, #203 지문도 바뀜) · R4 집계 결측 미확정화·제출 수 분리(15/17 실패→17/17, 12-01 수치 불변) · STRICT 신규 REAL 거절·목록 LIMITED_TEST/TEST_TOOL 후보248e44a6(6/6·관련27/27). push·배포0. [제출](evidence/claude-followup-20261202/README.md)

**12-02 아침 회수·검토:** 야간200파일 해시 일치, 179시료·읽기 실패0/경보1·22시 원문⚪. 후보 근거59/59·API/화면 개발 수용. 연속 감시 오청산·집계 결측의0확정 반례를 직접 재현해 보완 지시. 운영 배포·주문0,10:30까지 서버 읽기 관측 시작 확인. [판정·지시](evidence/review-claude-overnight-20261202/REVIEW.md)

**12-01 밤 Claude 제출(운영0):** 94연속감시후보(대역34/34)·파일전용원인집계(13/13,12-01요약)·읽기API오류코드dea4d141(MVC14/14·관련91/91)·노출점검설계·과거포지션표시cdd901f8(e2e10/10·관련15/15)·전략31개1차검토(GRID재기동의존재현,STRICT생성미차단), 모두검토대기·삭제0. [인계](evidence/claude-overnight-20261201/README.md)

**12-01 전략 수명 관리 반영:** 전략별구조·입력·실행·비용·재현·중복검토와유지/제외/폐기/코드삭제기준,첫주판정/월말존치목록을계획화.밤에는전체목록·203/94우선검토추가.실제코드/거래이력삭제0. [계획](STRATEGY_REVIEW_PLAN.md) · [지시](evidence/strategy-review-order-20261201/CLAUDE.md)

**12-01 월간 병행 계획:** 12월계획§5에 주차별 단계·원인별기록·강제청산구분·5만원표본한계 반영.94연속감시/파일집계 후보를Claude야간최우선추가,실제재시작·한도변경0. [계획](DECEMBER_SMALL_LIVE_PLAN.md#5-12월-실제-운용과-원인-진단-계획12-01-추가) · [후속](evidence/dec-parallel-operations-20261201/CLAUDE.md)

**12-01 17:05 배포·인수:** backend검증jar그대로/프런트서버빌드1회→46e78907실제반영,컨테이너재시작0·인증GET5경로200·대표실제화면확인.203RUNNING/94STOPPED·한도불변.서버야간관측실제시작·첫경보0. [결과](evidence/deleteguard-deploy-20261201/RESULT.md) · [Claude 지시](evidence/overnight-order-20261201/CLAUDE.md)

**12-01 16:53 종료 결과 회수:** #94 16:34:50 COMPLETE/gatePASS·SOL매수1/기한청산매도1·잔량0·현금差0,현금변화−63.71595169원.#203유지/누적한도불변·배포0. [근거](evidence/pair94-complete-20261201/README.md)

**12-01 모의 이력 보완 수용:** 46e78907 F1~F3 코드·대표 캡처 확인, 제출 근거14/14 작업·블롭 일치, 총괄 FE build1회 rc0/35페이지·소스불변. backend 재시험·jar·운영반영0. [결과](evidence/review-paper-history-guard-20261201/REVIEW.md)

**12-01 Claude 모의 이력 F1~F3 보완 후보 제출(프런트만, 운영 접속·배포·삭제 0, 검토 대기):** `46e78907`(1cf01b83 위). 한 판정 함수로 표·카드·선택·버튼·클릭 직전 검사 통일, STOPPED만 정지·청산 대기 별도 배지·기타 '상태 미확인: 원값', 계약 필드 누락·충돌은 요청 불가. 조회 실패/갱신 실패를 빈 이력과 구분하고 잠금, 금지 행이 섞인 선택은 명시 거절. tsc·eslint 통과, 새 경계 합성 시험 10+대표 3 = 13/13, 삭제 호출 0. backend 회귀·jar·FE build 반복 안 함. 캡처 육안 확인은 못 함(도구 제한). [근거](evidence/paper-history-guard-20261201/README.md)

**12-01 모의 이력 UI 총괄 검토:** FE6파일/근거12/12/실제캡처2장확인. 레이아웃개선확인·청산대기선택/불명종료/조회실패0건표시보완요청,운영미반영·기존backend검증유효. [검토·최소후속](evidence/review-paper-history-ui-20261201/REVIEW.md)

**12-01 Claude 모의 이력 화면 가독성 후보 제출(프런트만, 운영 접속·배포·삭제 0, 검토 대기):** `1cf01b83`(기점 4af5bf6c). 1024px↑ 8열 표·↓ 카드, 실행 중/종료/보존 대상 배지 분리·삭제 불가 이유 글자 표시·상세 유지, 수익률 null 중립 '평가 불가'·초기자금 null '-'. 합성 시험 1280/390×밝음/어둠+삭제보호 6/6, 가로 넘침·잘림 0. [근거](evidence/paper-history-ui-20261201/README.md)

**12-01 13:36 통합 검증 통과:** 4af5bf6c 전체1,973건(성공1,850/skip123/실패·오류0),NET-GUARD활성202클래스·차단0. FEbuild/LFjar각1회성공·리소스97LF·원문315파일ZIP해시불일치0·jar24차이모두예상클래스. 운영미반영/#94 SOL보유유지. [최종결과](evidence/review-delete-guard-final-20261201/RESULT.md)

**12-01 최종삭제보호 검증/실운영:** c346검토뒤PAPER동시시작재현실패1→3줄보완통과1,통합4af5bf6c 전체회귀13:14진행·FEbuild1회성공/운영미반영. 제출원문17개줄바꿈보존보충c7c7df0d로블롭19/19일치. 13:08 #94 SOL실매수1·반영5,502.74922461원·수량/WS정상·확정누적15,456.93132836원. 10시보고/09:30장부1회회수해시5/5. [검토·현재결과](evidence/review-delete-guard-final-20261201/REVIEW.md)

**12-01 Claude 삭제 보호 최종 후보 제출(운영 접속·삭제·배포 0, 검토 대기):** `c346b585`(시험 `115c086f`←`5ab4c7b6`). 모의 단건 삭제 409/400/404/204(종전 거절이 500), LIVE·DYNAMIC DELETED 재시작을 동기화·잠금·배정 전과 행 잠금 뒤 두 번 거절, 다건 잠금 ID 오름차순, 주석 403→409 등 정정. H2 기점 15/19 실패→후 관련 88/88, 격리 PG V96 새 DB 기점 2/8 실패(잠금 순서·경합)→8/8. 전체 회귀·FE 빌드·화면 47 미실행. [근거](evidence/delete-guard-final-20261201/README.md)

**12-01 삭제보호 후보 검토:** 근거13/13·후보23파일범위확인. 서비스보호방향수용/운영미반영, HTTP단건거절·DELETED시작·PG경합/일괄롤백후속지정. 현재203/94운용유지·11:49추가주문0/누적9,954.18210375원. [검토·다음작업](evidence/review-delete-guard-20261201/REVIEW.md)

**12-01 Claude 삭제 보호 후보 제출(운영 접속·삭제·배포 0, 검토 대기):** `5ab4c7b6`(기점 8bba0079←44ab73de). REAL·모드 미확인 LIVE/DYNAMIC 삭제 거절·삭제 시 장부만 CLOSED 제거·PAPER는 종료 상태+잔여 없음만, DB 초기화 LIVE/PAPER DELETE 전 거절, 모의 522~587 단건·다건 거절(다건 전부 아니면 전무). 서비스 시험 보호 전 27/31 실패→후 영향 57/57, 화면 47/47(쓰기0). [근거](evidence/delete-guard-20261201/README.md)

**12-01 정리 후보 총괄 검토:** 제출근거11/11·FE5파일범위확인, 분류·이력분리방향수용/운영미반영. 삭제로OPEN→CLOSED·초기화전량삭제 위험 확인, 서버삭제차단·보존PAPER보호 후보를 다음 우선작업으로 지정. PAPER CLOSING 거절표현은현코드와달라정정요청. 11:06 203/94정상가동·추가주문0. [검토·Claude지시](evidence/review-cleanup-prep-20261201/REVIEW.md)

**12-01 Claude 데이터 정리 준비 제출(운영 접속·삭제·배포 0, 검토 대기):** 보존 필수/보관 가능/삭제 후보 분류, 삭제 경로 격리PG 16/16 — DB초기화 LIVE는 운용 중 203·한도 회원 세션·주문까지 물리 삭제, PAPER 초기화는 없는 표로 현재 실패, 모의 이력 삭제는 522~587 보호 없음, LIVE/DYNAMIC 삭제는 OPEN을 매도 없이 CLOSED. 프런트 후보 `8bba0079`(운용 중/시작 전/종료 이력, 과거 상세 유지) Playwright 45/45. [근거](evidence/data-cleanup-prep-20261201/README.md)

**12-01 10:33 #94 실제 병행 가동:** r2 소유 분류 수용·운영 사전 읽기 통과, epoch Decimal 저장형식1줄 보완10243317 후 시작1회. 10:35 #203/#94 RUNNING·94판단7건/GAS BUY는기존블랙스완가드차단·추가주문0·누적9,954.18210375/5만원. 감시·보조감시생존/최대약16:34 #94만청산정지, #203유지·완료아님. [실제결과·회수](evidence/review-pair-monitor-r2-20261201/STARTED.md)

**12-01 Claude #94 감시기 r2 제출(R1 보완, 운영·SSH·시작0, 검토 대기):** 소유 분류를 한 곳·NULL 안전(FOREIGN_REAL+UNKNOWN 집계)으로 바꿈, `pair_monitor.py`만 변경(`f08ce224`). 실제 수정 SQL→decide/arm 격리PG 25/25(같은 경계 r1은15/25), 합성38/38. r1 보존. [r2 근거](evidence/dynamic-pair-monitor-r2-20261201/README.md)

**12-01 Claude #94 병행 감시 후보 제출(운영·SSH·시작0, 검토 대기):** #203 읽기 전용·#94만 시작/정지, 제품 한도 GET 기준·203+94 실제 반영 현금/BTC 대조·미정산 보류, 단일 시작/응답불명 재요청0/배치 잠금/보조감시. 합성38/38·격리PG18/18. 기한 제안 6h·늦어도12-01 23:00 KST, 감시예산16,541.25·203몫20,050. [후보·해시·남은 조건](evidence/dynamic-pair-monitor-20261201/README.md)

**12-01 동적 준비:** 사용자선택은기존DYNAMIC94·1만원. 08:19실측STOPPED/가용1만원/주문·보유0·CMIV2 H1/상한5,500/BTC·ETH제외유지. 新3만원/BREAKOUT생성·설정변경없음. 203과병행할새감시후보가필요하며94아직재시작안함. 예정08:30F1전용작업2694329준비·F2비활성. [구성·Claude병행감시지시](evidence/dynamic-dec-prep-20261201/PLAN.md)

**12-01 08:18 Claude 야간 W1~W3 제출(07:45 인계 기한 넘김, 운영·SSH·F1/F2 0, 시작 승인 아님):** W1 [아침 체크리스트·블록 출처](evidence/morning-prep-20261201/CHECKLIST.md) — F2-1 `SHA=62c673df`(OPS 3-1 `d158e836…`; 44ab에는 RUNBOOK·OPS 3-1 없어 0바이트), F1 패키지 검사기 30/30. W2 [파일 판독기](evidence/night-observe-reader-20261201/README.md) 합성 20/20, Codex 회수본 판독 `OBSERVATIONS_FINISHED`·184스냅샷 고정값 이탈0(GO 아님, 원문 10시🔴·22시⚪ 유지). W3 [12월 기록 서식](evidence/dec-record-form-20261201/FORM.md) — 보유평가가·순입출금·12-01 00시 기초평가·월귀속 미확정. 후보 가지 `candidate/overnight-prep-20261201`.

**12-01 08:09 실제 확인:** 야간배치07:55정상종료·182/182관측UP/무거래/사용액불변. 현재운영44ab·양컨테이너기존이미지/재시작0·SID203CREATED/주문보유0. 누적9,954.18210375/5만원·계좌KRW55,843.27272433/BTC0. 22시원문⚪계획재생성로그공백유지·밤ERROR7은설치P_IO7/7/DB획득timeout0. 당일F1/F2미실행·휴대폰미확인. 새Claude야간제출미확인. [아침 근거](evidence/morning-status-20261201/README.md)

**11-30 야간 지시:** 내일08시까지 Claude는아침실행출처검사·파일전용야간결과판독·12월기록서식순으로로컬준비. 운영은Codex단일담당/기존서버관측만유지,새배포·주문·시작예약없음. 당일F1/휴대폰확인전Go아님. [야간지시서](evidence/overnight-order-20261130/README.md)

**11-30 17:56 최종 회귀 통과:** Telegram컨텍스트수명보완69290abe 전체1,914=성공1,799/skip115·실패/오류0·NET-GUARD설치/외부차단0,제품차이0·재빌드/재기동0. F1은기록안전LF보충원문서버준비완료·미실행. Docker제외수용/뉴스분류설치보류. [최종결과](evidence/review-claude-followup-20261130/RESULT.md)

**11-30 17:45 Claude 후속 검토:** 제출61항목체크섬일치. F1기록실패4곳보완·직접12/12·운영가정5/5일치·LF원문서버구문3/3, F1/F2미실행. Docker제외/시험수명보완개발수용·N03분류설치보류. Telegram컨텍스트보완69290abe의최종회귀17:36진행중·jar/재기동없음. [판정·채택F1출처](evidence/review-claude-followup-20261130/REVIEW.md)

**11-30 Claude 12월 준비 보완(완료·검토 대기, 운영0):** §0 F1 새 출처 초안(44ab73de·backend7b936521/StartedAt07:36:42Z·frontend710131b5·V96 핀+누적한도 GET 관문, 대역경계38/38, 기존 tee비교 기록공백 재현·미수정 보고) [근거](evidence/f1-source-44ab73de-20261130/README.md) · §2 `.dockerignore` 후보`abe18b64`(실제 context97→96·로컬빌드rc0) [근거](evidence/fe-dockerignore-44ab73de-20261130/README.md) · §1 원인=`TelegramTestIsolationTest$SchedulerProfile` 캐시 컨텍스트의 실제 health 점검(2클래스 재현→`@DirtiesContext` 후보`7f138a2b` 차단0, 전체회귀/jar 미실행) [근거](evidence/sched-isolation-44ab73de-20261130/README.md) · §3 CryptoPanic null 정확형식 분류 후보`225f2b75`(파일입력13/13, 미설치·12-01 전 설치 시 F1 INSX 멈춤) [근거](evidence/n03-cryptopanic-class-20261130/README.md)

**11-30 16:43 준비 후속:** 사용자 명시승인 뒤 SID203 회원/epoch2키 정합화·동일이미지16:36 재기동·5만원/사용액불변·시작0. 서버읽기배치2211714 실행, BTC20/20·기존위험/자본단계일치. 오늘10시N03 원문🔴뉴스미분류1 유지. [결과·Claude 지시](evidence/dec-readiness-20261130/README.md)

**11-30 16:27 실제 반영·인수:** 고정44ab73de(backend제품12af16c0), backend7b936521·frontend710131b5 반영·재시작0. 인증 GET 5경로200·실제 브라우저 LIVE215/DYNAMIC94 및390px 화면 확인. 누적9,954.18210375/50,000원·REAL실행0. 전체회귀의 외부 상태 점검 차단1실패는 유지하며 성공으로 세지 않음. [반영 근거](evidence/review-read-api-12af16c0-20261130/DEPLOY_RESULT.md)

**11-30 통합FE수용/최종검증 후속:** 44ab73de 근거21/21·backend12af동일확인.첫전체회귀1실패로jar미실행; BTC둘째회차키의구조적충돌직접재현·시험보완532d321a 4/4 후전체r2실행중.제품변경/운영반영0. [검토·다음 순서](evidence/review-frontend-44ab73de-20261130/README.md)

**11-30 FE 읽기 API 통합 후보 제출(운영0):** 12af16c0 위 FE03 3커밋 원문 이식(patch-id 3/3)+`44ab73de`(frontend만, backend 차이0). LIVE·DYNAMIC 공용 OrderView 주문 표(실패 원문 비공개·식별값 꼬리·정산 확정 표시 없음·정정·부분 체결)·DYNAMIC 주문 탭(범위/쪽/정렬 검사)·설정 탭 시험 누적 한도(prior 포함·비회원 REJECT 차단·blocking 우선). 통합 11/13→시험 기대 URL 수정 2/2, 최종 상세+목록+통합 55/55, build 성공, GET501건 전부 MSW·쓰기0. backend 회귀/jar 미실행(Codex). [근거](evidence/frontend-readapi-12af16c0-20261130/README.md)

**11-30 총괄 검토·아침 회수:** 읽기API12af16c0 소스/근거13항목 일치·개발범위수용,격리LF 전체회귀진행·운영반영0.야간DYNAMIC94 무매수완료/gatePASS/현금일치·아침비용9,954.18210375원,REAL실행0.22시N03은⚪구간로그미확보 유지. [근거·프런트통합 지시](evidence/review-read-api-12af16c0-20261130/README.md)

**11-29 읽기 API 1단계 구현 제출(운영0):** 후보 `12af16c0`(7afb기점, backend만). LIVE 세션주문 허용DTO(Page모양 유지·responseJson/clientOrderId/intentOwner/failedReason/거래소번호전체 제거)·DYNAMIC 주문페이지·시험한도GET(check와 같은 집계 공유, REPEATABLE READ 스냅숏, 실패503). H2 33/33·격리PG 15/15(기존 한도 승인/동시 7/7 불변), 기점 같은시험 13/14 실패. 수용 전. [근거](evidence/read-api-stage1-20261129/README.md)

**11-29 FE 후속 검토:** 48539956·913f5ebf 개발범위수용·실제화면/공통판정확인·근거40/40. backend/API설계의a~c결정과 독립 주문DTO/동적주문/한도GET 구현범위 고정.운영반영/브라우저재시험0·야간collector생존확인. [검토·다음 지시](evidence/review-frontend-913f5ebf-20261129/README.md)

**11-29 야간 읽기 API 계약 설계(구현0):** DYNAMIC 주문 페이지(허용 필드 DTO)·세션별 구독/감시 판정·저장/주문원천/평가 손익 분리·시험 누적 한도 조회의 원천·누락·최소 계약·검증 사례·우선순위. 기존 LIVE 주문 API 의 엔티티 직렬화(responseJson 포함)와 WS receivedAt=거래소 tms 를 알림. [설계](evidence/read-api-contracts-20261130/README.md)

**11-29 야간 FE 목록 정리 제출:** 후보 `913f5ebf`(48539956 위, frontend만, 운영 반영0). LIVE·DYNAMIC 목록 같은 열·상태 필터(불명 포함)·ID/전략 검색·정렬·복귀 유지·390 카드, 실패≠0개·오래된 자료 표시, 모든 제어 확인창. 목록 11/12→선택자 수정 1/1, 최종 상세+목록 42/42, build 성공. [근거](evidence/frontend-list-20261129/README.md)

**11-29 야간 FE F1~F3 보완 제출:** 후보 `48539956`(eaec4494 위, frontend 7파일만, 운영 반영0). 저장 실현손익 표기·순손익/가정손익 철회, 신선·불명0·포인터 일치일 때만 보유0, 수량0은 ENTRY_REJECTED·주문0일 때만 무거래. 브라우저 29/30→시험 문구 수정 후 해당 1/1, build 성공. [근거](evidence/frontend-stage1-fix-20261129/README.md)

**11-29 야간 추가 준비:** 기존 실전 노출/한도 유지, PC 독립 유한 읽기·보존 collector와 직접8경계 확인(실제rc0). Claude 상세 보완 뒤 목록/읽기API설계 후속 지시 작성. 배치 등록·실제 실행은 결과 파일로 구분한다. [근거·후속](evidence/overnight-20261129/README.md)

**11-29 20:13 총괄 FE 검토:** eaec4494 구성 방향 수용·운영 반영 보류. 실제 시험 세션 GET 4경로 형식 확인. 손익 정의·오래된 자료의 확정0·수량0의 무거래 단정 보완 지시. DYNAMIC94 RUNNING/BUY0·누적9,954.18210375원. [검토와 후속 지시](evidence/review-frontend-eaec4494-20261129/README.md)

현재 할 일은 [현재 계획](LIMITED_LIVE_TEST_PLAN.md), 문서 선택은 [시작 안내](START_HERE.md)를 따른다. 이 파일은 최근 결과의 색인이며 정책·운영 핀을 별도로 복제하지 않는다.

## 최신 제출과 수용을 구분한다

**11-29 프런트엔드 1차 후보(제출, 운영0):** Claude가 7afb기점 후보eaec4494로 LIVE·DYNAMIC 상세2경로를 요약/탭/모바일·밝은/어두운 화면으로 재구성. 확정0·미확인·조회실패·오래된자료·상태불명을 구분, backend/PAPER/권한 불변. 로컬3100·MSW합성17상태 브라우저21/21·GET99건 전부목·외부0·tsc/lint/build통과. 수용·배포 전. [근거](evidence/frontend-stage1-20261129/README.md)

**11-29 프런트엔드 병행 지시 준비:** 사용자가 Claude 후속/프런트엔드 착수를 문의해 7afb기점 독립후보의LIVE/DYNAMIC상세2경로·표시진실성/디자인/로컬검증 범위를 고정했다. main과기점frontend8경로차이를확인해PAPER평가/렌더검증되돌림을금지했다. 구현/운영배포완료 아님.19:34 DYNAMIC94 실제RUNNING/매수0·한도정상 확인. [지시](evidence/frontend-stage1-order-20261129/README.md)

**11-29 19:26 총괄 실제반영:** 후보7afb5df5 수용·추가env연결3/3·회귀1,896건실패0/통과1,784/skip112·LFjar1회(변경클래스1추가5). backend19:12:26이미지0368f867/V96/frontend불변·5만원누적보호활성. LIVE215무거래gatePASS정지→DYNAMIC94비용인계/19:23시작·RUNNING/판단있음/BUY0. WS유휴/기존캔들404분리확인, 진행중이며수익성미확정. [결과](evidence/review-trialcap-20261129/RESULT.md) · [실제동적실행](evidence/dynamic-guarded-20261129/STARTED.md)

**11-29 누적 원가 한도 제품 후보(제출, 운영0):** Codex 후속 지시대로 계좌 잠금 안 판정·설정 고정(시험ID/기준시각/외부원가/회원)·미확정 상한·조회 실패 롤백·동시 직렬화를 격리PG로 확인(후보7/7, 기점6/7 실패), 기존 46/46. 수용 전. [근거](evidence/trial-cost-cap-candidate-20261129/README.md)

**11-29 18:21 총괄 실행:** Claude2dc83e33 블롭19/19 검토·외부감시 직접결함 보완12경계 통과. ETH#214 무거래 정상종료 후 추가CREATED와 옛단독 전제충돌로 배치중단 확인·원문유지·무노출 비용 인계. 새 LIVE전용 출처98d4e865로#215 RUNNING·감시/보조감시 확인·BUY0·누적9,954.18210375원. 동적 반복 시작은 내부누적한도 후보 전 보류. 제품/빌드/재기동0. [진행](evidence/live-monitor-reviewed-20261129/STARTED.md)

**11-29 #215·#94 감시·종료 실행안(제출, 운영0):** 단일 DB 재계산 비용 집계·ETH 인계 검사·DYNAMIC 반복 매수/정지/비상 1회/보조 감시·다중코인 잔량/현금 대조·LIVE#215 v4 연결·결과표. 합성100/100·격리PG25/25. 외부 정지 한계와 최소 제품 변경 제안 포함, 수용 전. [근거](evidence/live-dynamic-monitor-20261129/README.md)

**11-29 14:48 추가 세션:** LIVE#215·DYNAMIC#94 각1만원 REAL/CREATED·주문/포지션0·생성 설정 DB 대조, 시작 미실행. 첫 사전검사 오류/POST0 보존 후 제품 부재=활성 규칙으로 수정한 r2에서 완료. [근거](evidence/extra-live-dynamic-20261129/README.md)

**11-29 ETH 실제 진행:** 입력0/격리 로더 실패 시도는 신규 생성0으로 보존. 별도 정상 수집기 초기 시작17경계 확인 뒤 LIVE#214 실제 시작·14:35 RUNNING/HOLD/BUY0. 누적9,954.18210375원/5만원. 정기 보고2회 회수·10:00 미분류 시세 통신2건,14:32 현재 ETH WS/REST 정상·정확한 복구 시각 미확인. [진행](evidence/eth-strategy-coldstart-20261129/STARTED.md) · [통신](evidence/connectivity-recovery-20261129/README.md)

**11-29 v1.264 야간 결과 회수:**13:56~13:57 실제 읽기,03:16 서버 COMPLETE 확인.4전략#210~213 각최대2h·신호HOLD/보유없는SELL·추가BUY0·모두정지/게이트PASS/현금불변。현재BTC/잠금/미결/보유0·프로세스종료·기존SID203/66세션/기동불변。누적원가9,954.18210375원/5만원。앱 실체결/전략수익성 미검증, 추가주문/배포0。[결과](evidence/strategy-night-result-20261129/README.md)

**11-28 v1.262~263:** 누적 매수+수수료5만원 사용자 확정. 첫 비활성거절·신규0 보존, 활성 선검사39/39→허용4전략 실제HOLD3/SELL1·BUY0·정지/게이트/잔량/현금 대조 완료. 고정4전략 야간 각최대2h/단일진입 실행안21/21,19:14 실제시작→19:15 프로세스/heartbeat·LIVE#210 RUNNING 확인. 누적확정9,954.18210375원, 새제품/빌드/전역 변경0. [짧은 결과](evidence/strategy-live-suite-r2-20261128/RESULT.md) · [진행](evidence/strategy-live-night-20261128/STARTED.md)

**11-28 v1.261 실주문 완료:**18:41 거래소 BUY1/SELL1, 매수+수수료9,954.18210375원·순손익/현금증감−10.19550429원·BTC잔량/잠금0。앱 장부 전체 운영 검증과 분리, 내일 예약 취소·추가 주문 없음。첫 인증 로딩 실패 POST0 보존, 정정 사본17/17·사후SID203/66세션 불변。 [결과](evidence/broker-smoke-now2-20261128/RESULT.md)

**11-28 v1.259~260 실제 운영:** 공식 점검 ID2 등록→#205 실제 HOLD/지문 일치→14:59 서버 기한 종료·BUY0·gate PASS·BTC0·현금 불변, 총괄17:59 회수. 일봉 마감에 맞춘11-29 09:03 유한 시험 실제 등록(PID382580·WAITING), 실체결은 미완료.18:04 DYNAMIC 필터7열/환경3키 읽기:상승추세·급락 제외false,18:06 SID203/66세션 불변. 추가 제품/빌드/회귀 없음. [결과](evidence/live-smoke-exec3-20261128/RESULT.md) · [서버 등록](evidence/live-smoke-dailyclose-20261129/REGISTERED.md) · [동적 설정](evidence/dynamic-runtime-read-20261128/README.md)

**11-28 v1.258 실제 결과/정정:** LIVE#204는 생성/시작 후 실제 판정 관문에서 막혀 매수0으로 정지, gate PASS·잔량0·현금불변. exp2는 생성 전 거절. 실제 운영 repository타입 확인으로 candle_data 공급 경로 진단/재빌드 권고 철회. 공식11-09 점검 공백5칸 누락 확인, 등록안은 미실행. 추가 백필/원문 일괄반출 거절은 우회하지 않고 공개GET/요약·해시로 대체. [근거](evidence/maintenance-1109-approval-20261128/README.md)

**11-28 v1.256 시험 진행:** 사용자 확인 후 서버 단일 job 시작14:00:59, LIVE#204 생성/검증/관측기 armed→RUNNING. 당시 매수0, 기한14:20:59에 자동 정지·gate/잔량 확인. 완료/실체결로 아직 세지 않음. [진행 근거](evidence/live-smoke-exec-20261128/README.md)

**11-28 v1.255 후속 준비:** 새 F/F1/N06 출처·실제 KRW/BTC/수수료/배정 읽기·APENFT 식별, 실주문v3 직접 영향12/12 및 P0 조립 rc1→0 재현. 사용자 수신/대응·기존 보유 분리 답변과 유한 관측/종료 연결은 미완료. 운영 제품 변경/생성/주문0. [상세·다음 순서](evidence/postdeploy-next-20261128/README.md)

**11-28 v1.254 기동 인수 수용:** 사용자 승인으로 총괄이 U2/U3/U4 각1회·모두rc0. backend1b719645/66c4eba8 12:10:38 기동, U4 12:40:57 완료. P0/추가재시작0·frontend/V96/66세션/SID203 유지, BLAST경보1회·뉴스/예외경로 미관측 구분. 실제 주문 없음. [기동 근거·후속 범위](evidence/d81b-u2u4-20261128/README.md)

| 구분 | 기준 | 상태 |
|---|---|---|
| **v1.253 시작 기록·초안 보완 수용** | [709aeedb 검토](evidence/review-709aeedb/README.md) | 시작 근거6/6·초안v2 27/27 일치. 서버 대기 유지·09세션 추가 실행 없음. 시각/gate/보유 범위 수용, 전체 실주문 실행 미승인. 총괄 새 서버 조회0 |
| **v1.249 §3 실주문 초안 v2** | [초안 v2](evidence/live-smoke-draft-v2-20261125/README.md) | 제출(운영 0). KST 고정 오프셋·POST 직전 재검사·gate 종료값 분리·보유 OPEN/CLOSING·A3 필요조건 표시. 검증 34/34·8/8·17/17·4/4, 원래 FAIL→0 반례 재현. 원문 수용·실주문 미승인 |
| **v1.252 §2 서버 배치 시작** | [시작 1회](evidence/server-batch-launch-20261125/README.md) | 제출. cffcfad9 취소 확인, ssh1회 해시7/7·목록15/15·충돌0 → launch rc0. 작업 d81b-u0u1-20261125T051448Z-2283028·PID2283036 분리·N03 대기(11-27 10:14). U0/U1 미실행, 재부팅 시 무재시작 |
| **v1.252 batch-r2 시작 승인** | [72901be3 검토](evidence/review-72901be3/README.md) | 근거27/27·수집4경계10/10·실제형식34/34 수용. cffcfad9 취소 확인 뒤 서버launch1회 승인, 등록 결과 즉시 보고. 27일N03/U0/U1만·U2 확인 유지, 총괄 서버 실행0 |
| **v1.251 서버 배치 검토·최소 보완** | [810a2f45 검토](evidence/review-810a2f45/README.md) | 근거33/33 일치. 수집 실패/stderr가 N03 PASS로 남는 파일 반례 확인, 현재 시작 보류. batch-r2 실패 전달4경계→실제 pins 형식읽기1회 승인. 완료 즉시 회수·27일 창 유지 |
| **v1.251 batch-r2 수집 실패 차단** | [batch-r2](evidence/server-batch-prep-v2-20261125/README.md) | 제출(서버 호출 1회, 배치 미등록). 4경계 10/10, 실제 pins 형식 34/34·핀 일치·stderr 0B. 시작 승인 시 cffcfad9 취소→batch-r2/launch.sh |
| **v1.250 §1·§2 서버 준비·배치 원문** | [서버 배치 준비](evidence/server-batch-prep-20261125/README.md) | 제출(실제 ssh 4회, 배치 미등록). 서버 환경 고정값 일치, 전용 폴더에 출처/배치 분리 전송·해시 일치, 합성 83/83·분리 실행 2/2. 수용 뒤 cffcfad9 취소→launch.sh 1회. v1.249 §1 블롭4/4 보충(ba267a31), §3 미착수 |
| **v1.250 서버 준비·배치 전환 지시** | [사용자 요청 반영](evidence/server-batch-transition-20261125/README.md) | 로컬 PC 의존을 줄이기 위해 서버 최소 환경 읽기·전용 폴더 파일 검증 승인. 유한 배치 원문 제출 후 실행 주체 전환. 27일 배포 창·R1=0·U2 사용자 확인 유지, 총괄의 서버 실행은 없음 |
| **v1.249 준비 검토·초안 보완** | [a38a34cd 검토](evidence/review-a38a34cd/README.md) | 로컬11블록·실행 틀 해시 일치. 준비 블롭3/4(blocks.json 줄바꿈) 보충, 실주문 시각·종료값·정지 보유 표시 로컬 보완 승인. 반올림 현금의 A3 확정 금지·27일 배포 승인 유지 |
| **v1.248 §3 로컬 준비** | [U0·U1 준비](evidence/d81b-u0u1-prep-20261125/README.md) | 제출(운영 호출 0). 452ac384 추출기·실행 틀 승인값 일치, 실행 폴더 11/11. 예약 f05e856c(11-27 10:14 N03)·cffcfad9(17:36 U0→U1, U2 없음), 세션 전용. 소액 시험 launch.sh TZ 창 검사 결함 발견(미수정) |
| **v1.248 출처 수용·U0/U1 승인** | [7b82d3a7 검토](evidence/review-7b82d3a7/README.md) | 30/30 일치, DIFFN48·RARX42 직접 대조. 452ac384를 유일한 B 실행 출처로 수용, 27일17:35~19:30 U0→통과 시 U1 각1회. 옛794480ea 대체·U2 사용자 확인 유지 |
| **v1.247 §2 로컬 결과(제출)** | [D81B-EXP1 출처](evidence/d81b-exp1-src-20261125/README.md) | 출처452ac384: NEW1b719645·DIFFN48·RARX42(직접 비교)·JARN900·JARM e8f42507·새 기록 경로. 3블록만 변경, 검증 핀·혼입5/5·jar·추출11/11·변조3/3. 서버·빌드 0. 해시 수용 대기 |
| **v1.247 B 포함판 채택** | [b2471cca 검토](evidence/review-b2471cca/README.md) | 블롭323/65/4/5 전부 일치. XML1881·실패0·건너뜀105, jar SHA·JARM900 재대조 일치. B 포함1b719645로 단일 배포 결정, 새 고정 출처 로컬 준비 승인. 옛 출처 실행 대기·U2 확인 유지 |
| **v1.246 §2 로컬 결과(제출)** | [최종 회귀·jar](evidence/one-entry-final-20261125/README.md) | 회귀1회 rc0·실패0(건너뜀105), LF jar1회 rc0 c631cf4d·JARM e8f42507·JARN900, d81 대비 변경7·추가2 = 제품4파일. 중복 실행 0, 운영 0. 배포 판단 대기 |
| **v1.246 r3 검토·회귀 연속 진행** | [a5f08222 및 r3 검토](evidence/review-a5f08222/README.md) | 사전 기대 대비 원문 판정10/10·실패 사유8/8 일치, 원 비교기2/10 기록 보존. 파일 재대조 수용, 진행 중 회귀 유지→조건부 LF jar1회. 결과 근거는 최종 커밋 블롭 대조 전 |
| **v1.245 검토·게이트 r3 승인** | [9d7ec7ed 검토](evidence/review-9d7ec7ed/README.md) | 163/163 확인. LIVE2/2·합성29/29 수용, 실제 게이트는 CLOSED size 가정 결함으로 FAIL. 게이트 v4 상태 기준 수정→격리 PG 추가 검증1묶음→조건부 전체 회귀·jar 각1회, 실제 매매 경로 반복 없음. 운영 추가 승인 없음 |
| **v1.244 검토·r2 승인** | [b4bcb83a 검토](evidence/review-b4bcb83a/README.md) | 근거4/4·5/5·155/155 확인, 게이트29/29 수용. r1 실제 경로는 잔액 기대값 결함으로 중단. 시험 기대45.02·매도 뒤10089.50 보완 후 PG r2 1묶음→조건부 회귀·LF jar 각1회 즉시 승인. 운영 추가 승인 없음 |
| **v1.244 §2 로컬 결과(제출)** | [PG r2](evidence/one-entry-pg2-20261125/R2.md) | 시험 1b719645 2/2 통과(45.02·10089.50·재진입 거절·정지·재시작 거절), 합성 29/29. 실제 세션 게이트 FAIL(CLOSED 포지션 size 잔존 → v3 `size<>0`). 회귀·jar 미시작, 게이트 v4 결정 대기 |
| **v1.243 후속 로컬 작업 승인** | [6ae82351 검토](evidence/review-6ae82351/README.md) | B 38/38·보충13/13 수용. B 포함판을 1만원 시험 경로로 선정, 복구 게이트·실제 매수 PG→조건부 전체 회귀·LF jar 각1회. 운영 실행 추가 승인 아님 |
| **v1.243 §3 로컬 결과(제출)** | [게이트 v3](evidence/one-entry-gate-v3-20261125/README.md) · [시험 원문 초안](evidence/live-smoke-draft-20261125/README.md) · [PG r1](evidence/one-entry-pg2-20261125/README.md) | 게이트 29/29. 실제 경로는 매수 체결 뒤 가용액 기대값(두 자리 반올림) 결함으로 중단, 뒤 단계 미실행. r2 승인 대기, 회귀·jar 미시작. 운영 0 |
| **v1.242 §3 로컬 결과(제출)** | [H2 2클래스](evidence/one-entry-b-h2-20261125/README.md) · [복구 SQL v2](evidence/one-entry-recovery-sql-20261125/README.md) · [1만원 안 v2](evidence/live-smoke-plan-v2-20261125/README.md) | B 로그 4개 보충 블롭 38/38. H2 11/11. 정리 대기 done_at IS NULL·미정산 열 추가(실행 0). 시험안 d81만=안 D, B 포함판=안 B. 운영 0 |
| **v1.242 출처 수용·조건부 실행 승인** | [a1d5fddb 검토](evidence/review-a1d5fddb/README.md) | EXP1 348/348. 11-27 17:35~19:30 U0→U1 각 1회, R1=0 필수·U2 사용자 확인. B 근거 34/38(로그 4개 누락) 보충 후 좁은 영향 확인, D81과 분리 |
| **v1.241 §3 1회 제한 B 후보(제출)** | [one-entry-b](evidence/one-entry-b-20261125/README.md) | 가지 candidate/live-one-entry-d81c3f2f c43e1f1a(d81c3f2f+4파일 110줄, Flyway 96·지문 코드 불변). 같은 시험 기점 5/12 → 후보 12/12(격리 PG15.13 9·순수 3): 재진입·동시·UNKNOWN/철회·새 트랜잭션 거절, 잘못된 값 13종 배정 전 거절, 조회 실패 비허용. 기점 r1·r2 시험기 결함 보존. main·D81 미통합, 운영 0회 |
| **v1.241 §2 정상 U0 출처(제출)** | [D81A2-EXP1](evidence/d81a2-exp1-src-20261125/README.md) | 출처 794480ea: U변수·U0만 변경(기록 ~/maint-d81-20261127-exp1, 있으면 멈춤 · 판정/r1-gate/ok-U0 기록 실패 보완, 유지보수 예외 없음). 추출 11/11, 파일 대역 14/14+기점3(낡은 touch 표지 인정 틈 확인). t1 로캘 grep 2건 실패 보존. 총괄 수용 전, 운영 0회 |
| **v1.241 자연 만료·B 후보 선택** | [0eb85715 검토](evidence/review-0eb85715/README.md) | 진단 19/19·U0 v2 170/170 블롭 일치. 11-27 17:35 이후 정상 U0 재확인 경로 준비, B안 별도 구현/직접 검증 승인. 운영 배포·실주문 미승인 |
| **v1.240 진단 수용·운영 1회 승인** | [64a34eec 검토](evidence/review-64a34eec/README.md) | 165/165 블롭 일치. KNOWN 대리 증거 미채택, 고정 사본 14:46~18:00 진단만 1회 승인. U0 기록 실패 보완·1회 제한 대안 비교 지시, 배포/주문 보류 |
| **v1.240 §3 로컬 결과(제출)** | [U0 보정 2판](evidence/u0-maint-draft-20261124/v2/README.md) · [1회 제한 비교](evidence/one-buy-limit-design-20261124/v2-comparison.md) | 필수 기록 실패→ok-U0 없음, 파일 4/4. 자연 만료(11-27 08:31Z 뒤 재확인) 권고. 1회 제한은 스키마 없는 옵션+의도 이력 안 권고. 운영 호출 0 |
| **v1.240 §2 진단 읽기(제출)** | [r1-diag4-read 1446](evidence/r1-diag4-read-20261124-1446/README.md) | READ_OK. R1 DYNAMIC 9 전부 KNOWN 부류·OTHER/NEW 0, 마지막 경계 11-27 08:30:10Z(다음 분 08:31Z). REAL 실행 상태·소유 불명 0. 다음은 U0 기록 보완·1회 제한 두 안 비교 |
| **v1.239 §3 로컬 결과(제출)** | [r1-diag-4](evidence/r1-diag4-20261124/README.md) · [U0 보정안](evidence/u0-maint-draft-20261124/README.md) · [1회 제한 설계](evidence/one-buy-limit-design-20261124/README.md) | 최소 진단 SQL·검사기·격리 PG 1묶음(시험기 결함 1건 보존·파일 보충)·빈칸 실행기. U0 106~107행만 바꾼 유지보수 사본(빈칸=원래 멈춤). 재진입 차단은 기존 코드로 불가 → 잠금 안 진입 횟수 상한 설계. 운영 호출 0 |
| **v1.239 조사 수용・다음 범위 확정** | [c00fb2bc 검토](evidence/review-c00fb2bc/README.md) | 7/7 블롭 일치. 최소 만료 집계용 격리 PG 1묶음 승인, 유지보수 U0와 매매 시작 분리 보정안·1회 진입 제한 설계 지시. 운영 호출/주문 미승인 |
| **v1.237 §3·v1.238 §3 로컬 결과(제출)** | [R1 종료 경로 조사](evidence/r1-closure-audit-20261124/README.md) · [실주문 시험안](evidence/live-smoke-plan-20261124/README.md) | 운영 호출 0. 주문 없는 종료 경로 4개, 유력 경로는 E 예약 거절(미확정). 연결 원천은 strategy_log. r1-diag-3 초안(PG 미검증)·만료 비교. 시험안: 9,950원 매수 1회 → 정지 매도, 선행 조건 R1=0·d81 인수 |
| **v1.238 소액 실주문 시험 허용 반영** | [시험 범위](evidence/live-smoke-authorization-20261124/README.md) | 사용자 1만원 수준 허용. 누적 매수대금+매수 수수료 1만원 이하 한 왕복 실행안 준비 추가. 실제 주문 0회, 배포·인수·구체 원문 검토 대기 |
| **v1.237 진단 수용·후속 지시** | [33a62bbb 검토](evidence/review-33a62bbb/README.md) | 19/19 블롭 일치. 로컬 Git에서 예약 거절·삭제·주문 없는 고아 정리 경로 확인. 과거 무거래 예외 확대 보류, 로컬 근거 연결과 배포 차단 해소안 작성 지시. U0/U1/U2 보류 |
| **v1.236 진단 읽기(제출)** | [r1-diag-read 1339](evidence/r1-diag-read-20261124-1339/README.md) | READ_OK. DYNAMIC 9 = 주문 0건·exit_reason NULL인 REAL CLOSED 포지션 9건(④ NO_SOURCE), A 0·LEG 0·혼입 0, AGE 0~6일. 원인 판정·배포 경로는 총괄 판단 대기 |
| **v1.236 실패 검토·진단 재승인** | [cc59b71a 검토](evidence/review-cc59b71a/README.md) | 제출 17/17 일치. 로컬 stderr 해시 일치·SSH 연결 종료 형식, 주소 원문 비공개·원인 미확정. 새 사본 bash -n 통과, 13:39~17:00 진단 1회만 재승인. U0/U1/U2 보류 |
| **v1.235 진단 읽기(제출)** | [r1-diag-read 11-24](evidence/r1-diag-read-20261124-1300/README.md) | 원격 2회: 설치 핀 rc0 일치 · SQL 호출 rc255(SSH 계층 추정, 미확정). 출력 0바이트, stderr OTHER 46B 해시만. 원인 집계 없음·재시도 없음. 총괄 판단 대기 |
| **v1.235 진단 1회 승인** | [34b39a7c 검토](evidence/review-34b39a7c/README.md) | 제출 34/34 일치·보존 PG 결과 수용. 별도 실행기에 승인 값과 서버 창 가드 고정, bash -n·로컬 가드 3경계 확인. 11-24 13:00~17:00 진단만 승인, 운영 실행은 아직 전. |
| **v1.234 §3 r1-diag-2(제출)** | [r1-diag2 11-24](evidence/r1-diag2-20261124/README.md) | 로컬만, 운영·SSH 0. SQL 9열 보완·검사기 열 수 선확인. 격리 PG 1묶음 통과(103행 일치·rc0 / 14s→rc3 / UQ 결손→rc7). 실행기 미실행(bash -n), 승인 값 빈칸. 운영 읽기 창은 총괄 확정 대기 |
| **v1.234 진단안 검토** | [fc1be13b 검토](evidence/review-fc1be13b/README.md) | 제출 9/9 블롭 일치. 실제 SQL UQ 열 수 모사 파일에서 검사기 rc1 예외 재현. 보완·격리 PG 1묶음·실행기 원문 제출 지시, 운영 읽기는 보류. |
| **v1.233 §3 R1 진단안(제출)** | [r1-diag 11-24](evidence/r1-diag-20261124/README.md) | 로컬만, 운영 호출0. R1 대조표·호출 경로(DYNAMIC 9는 배포 후 LIVE 진입도 거절). 금액 없는 r1-diag-1 + 호출안(a1-read 계약). 파일 입력 대조 기대14/14·변형13/13. SQL 문법·PG 미검증, 실제 읽기 1회 범위는 총괄 확정 대기 |
| **v1.233 U0 중단 수용** | [5caa36e0 검토](evidence/review-5caa36e0/README.md) | 제출 체크섬 24/24 블롭 일치. R1 원인·중복·모드 구성을 금액 없이 구분하는 로컬 초안 지시. 운영 진단·재시도는 미승인. |
| **D81A2 U0(제출)** | [U0 11-24](evidence/d81a2-u0-20261124/README.md) · [N03 11-24 10:00](evidence/n03-1124-1000/README.md) | N03 1회 rc0 🟢(계좌 조회 실패 반복·회복 미확인 🟡). U0 10:30~10:31 KST 1회 rc=1: 배포 전 읽기 v3 R1 판정 불가 DYNAMIC 9 → 멈춤. 변경 없음, U1 미실행, 재시도 없음. 사용률 미확인 |
| **최근 운영 회수(제출)** | [N03 11-23 22:00](evidence/n03-1123-2200/README.md) · [U0·U1 준비](evidence/d81a2-u0u1-prep-20261123/README.md) | 예약4bc9e12a 서버22:14:16 KST 1회 rc0·표준오류0, 원문4 일치. 🟢 새 🔴 없음, ERROR1 계좌 조회 통신 실패 단발 🟡. D81A2 재추출11/11·실행 폴더·인수표 기입. 11-24 예약3건 유지, 추가 예약 없음. 사용률 미확인 |
| **v1.232 운영 대리 위임** | [실행 지시](evidence/operator-delegation-20261123/README.md) | 11-24 10:30~12:00 D81 U0/A2·U1 1회 승인, U2 직전 사용자 확인 1회. 야간 준비/N03·인계, 무인 재기동/실전 시작 없음. |
| **최근 총괄 판정** | 3444c40c · [v1.231](evidence/review-3444c40c/README.md) | r6 개발 준비 수용: 24/24, 연결 소유 1사례·창 2경계 보존 결과 확인. 운영자 회신/실행 승인 대기, 추가 시험 없음. 11-24 18:00 인수표 마감. |
| **r6 개발 결과(범위 수용)** | [묶음 r6](evidence/bundle-1124-r6-20261123/README.md) | v1.230 §2 두 곳 마감: 소유 불일치 연결이면 금액 절 전 `LINK_OWNER_MISMATCH`·LINKX 개수만(구판 40개/100,005원 혼입 재현→보완판 미반출), curl 직전 창 재검사(정상0/경과1). proj/finish 바이트 동일로 파일7 연결. §3 최종 판단표, 운영자 칸 미회신. 운영 호출0·N03 4bc9e12a 존재 확인 |
| **최근 총괄 판정·다음 지시** | 80d4e4a3 · [v1.230](evidence/review-80d4e4a3/README.md) | r5 근거81/81·제출82파일 일치·PG4/4·파일7/7 범위 수용. 수집안 소유 연결/계좌 직전 창2곳만 마감→11-24 18:00 승인·인수표→승인된 운영 반영/실제 인수 단계. 새 연결1사례·순수 창2경계만. FD/FE는 현재 범위에서 제외, 추가 운영 승인 없음 |
| **최근 개발 결과(r5 범위 수용·마감 지시)** | [묶음 r5](evidence/bundle-1124-r5-20261123/README.md) · 제출80d4e4a3 | LIVE#203 REAL 선행 관문·계좌 오류/반출/기록 실패·같은 소유 원천의 잔여 원가 보완을 검증 범위에서 수용. 생산 원문의 소유 연결/계좌 직전 창2곳은 미완료, 실제 운영/가짜SSH 미실행. 기존4/7사례 재실행 없음 |
| **프런트엔드 후속 요청 반영** | 사용자2026-11-23 · [프런트엔드 계획](FRONTEND_DEVELOPMENT_PLAN.md) | FD15를FE01~FE06으로 구체화. 심플한 디자인·공통 세션 목록/상세·풍부한 주문/거래/판단 데이터·모바일/테마·코드 정리. 12월1일 실운영 이후 안정 확인 뒤 착수 선정, 현재 구현/빌드/운영 변경 없음 |
| **후속 개발 요청 반영** | 사용자2026-11-23 · [후속 개발 목록](DEVELOPMENT_BACKLOG.md) | FD01~FD16 후보·우선순위·완료/착수 조건 등록. 자금/정산 이력·관측/알림·위험 정책·개발 효율·전략 선택형LIVE까지 연결. 현재v1.229 범위/일정·시작 조건은 유지, 제품/운영 변경 없음 |
| **최근 개발 결과(일부 수용)** | [11-24 묶음 r4](evidence/bundle-1124-r4-20261123/README.md) · 보정 7b2e1f26·제출825d7efd | 캐시 제외·목록·A3 v3 구간 수정·월손실 원천 누락 정정 수용. 새 읽기는 미실행이며 위 보정 필요. A3 '충분'은 변화 원천 없어 보류, D81A2 준비와 별도. 운영자 칸 미완료·추가 운영 호출0은 개발 보고 |
| **최근 개발 결과(일부 수용)** | [D81A2 새 출처](evidence/d81a2-src-20261123/README.md) 65a384e5·근거 8edb7d22 · [11-24 묶음 r3](evidence/bundle-1124-r3-20261123/README.md) | 제출821158a3. r1 7/8·r2 8/8 원문 보존, 새 출처 준비 수용. A3 필수 근거 누락 보류 방향 수용·축 구간 보완 필요. 월손익 M1 −5·M2 0·M3 미확정과 최신 경로 수용·실제 원천 읽기 미완료. 77+11목록 중 캐시4개는 작업 근거 제외. 운영 호출0은 개발 보고 |
| **최근 개발 결과(로컬 수용·묶음 보완 지시)** | d0474d3a [가짜 경계 r1](evidence/a1-fake-boundary-20261123/README.md) · [11-24 승인 묶음](evidence/bundle-1124-20261123/README.md) · [v1.226](evidence/review-d0474d3a/README.md) | r1 27/27·가짜 강제/생산 stderr 정지 보완 로컬 수용. 근거412+문서2 일치,누락 로그12개 총괄 보충·목록421항목 보존. A2 실패 시 원문 반출·A3 반올림/시각·월중 손실/월말 원천 보완 필요. N03 22:14 예약 복원 지시,새ID 미확인. 운영 접속/PG/시험 재실행 없음,A1 미승인/post20 유지 |
| **미승인 운영 읽기 사건(보존·후속 지시)** | [A1 13:07 사건](evidence/a1-incident-20261123-1307/README.md) · [v1.225](evidence/review-a1-incident-20261123/README.md) | 목록79/79 일치. PC13:07:50~13:08:05 여섯 실행·원격12호출, 모두READ_OK여서 가짜 실패 경로 검증0건. A1 미승인·post20 유지. 초안/사건 원문 보존, 가짜 절대 경로/해시·대체 실행 금지 가드 후 로컬 시험과11-24 배포·대조 묶음 준비 지속. 총괄 운영 접속 없음 |
| **최근 운영 읽기(수행 수용·수집 불통과)** | [11-23 10:36](evidence/pm-read-20261123-1036/README.md) · [v1.224](evidence/review-6c8111f9/README.md) | 목록37/37·제출 근거45파일 일치. PRE0 rc0·15s/2s→READ_OK·post20 유지. 소유 없는LIVE 주문7,026/포지션199는 종결 상태이나 생성 경위/정산 미확정. P0는 제공 로그 안 패턴 미발생, 두 세션 표RUNNING0·SID203 CREATED/연결 주문0. DB 표지는 정확한 스냅숏 시점이 아님. 실제 W1/W2·R2·P7/F3 소비 금지 유지, A1 원문/해시와11-24 배포·대조 묶음 준비 |
| **최근 운영 회수(수용)** | 8861a3da [N03 11-23 10:00·장부](evidence/n03-1123-1000/README.md) · [v1.223](evidence/review-8861a3da/README.md) | 20/20·제출21파일 일치·원문4/장부 서버 해시 일치. 예약8d0db7de 서버10:14:34~38 KST 1회, rc0·표준오류0. 🟢 새 🔴 없음, ERROR15는BLAST·미분류0, SID203 CREATED/20,200·장부 차이0. 다음22:00 예약b2bd9036은 보고값 |
| **최근 개발 결과(준비 범위 수용)** | 963d9e62 [동적1 제안 §9](evidence/dec-dyn1-final-20261123/README.md#9-v1221-2-보완--제안-설명과-실제-유효-조건-구분-2026-11-23-100x-kst) · [v1.222](evidence/review-963d9e62/README.md) | 목록2/2·제출3파일·§1~§8 보존 일치. 요청/응답/저장 대조·설정 미관측·손절/평가/월 경계 설명 보완 수용. 공유 목록 동일성은 필터 조건부, 환경변수 부재는 유효 값 확정과 구분. 배정30,000원·R1/R2는 제안, 오늘 읽기 원문/창과11-24 준비 기한 유지. 운영 조회·시험 없음 |
| **최근 개발 준비(보충 수용·제안 검토)** | 54b9d417 [고정1 보충§6](evidence/dec-fixed1-prep-v1219-20261123/README.md) · [동적1 제안](evidence/dec-dyn1-final-20261123/README.md) · [v1.221](evidence/review-54b9d417/README.md) | 목록4/4·제출5파일 일치·기존§1~§5 보존. 보충§6 수용, 동적1은 유효 설정/공유 갱신·손절·평가/종료 설명 보완 후 최종 판정. 배정30,000원 제안 유지, 오늘 읽기 원문/창과 일정 불변. 새 운영 접속·재시험 없음 |
| **최근 개발 결과(로컬 범위 수용)** | 6ca53da6 [G1 SQL·읽기 실행안·R2 연결](evidence/parallel-monitor-followup-20261121/README.md) · [v1.217](evidence/review-1df256c7/README.md) | 후속784·N03 18/18=820항목 일치, 독립15조건 충족. SQL2/2·가짜SSH 최종8/8·합성연결4/4 수용, 앞 실패/예약 이름·로컬전용 원문 보존. 11-23 지정창/PRE0 확인 조건으로 pm-read-2 1회만 허용, 실제 실행은 아직 없음 |
| **최근 개발 결과(로컬 범위 수용·실행안 보류)** | d65c2c2f [SQL/P0·읽기 승인안](evidence/parallel-monitor-check-20261121/README.md) · [v1.216](evidence/review-40a2fda5/README.md) | 새255·N03 17·기존170/721/581=1,744 블롭 일치. PG0/4→4/4·P0 5/5 연결. DYNAMIC 실자금 제외와 읽기 관문/종료값·시각 축 보완 전 실제 읽기 불허. 합성 R2 연결은 실제 등록표 없이 가능, 기존 시험 재실행 없음 |
| **최근 개발 결과(로컬 범위 수용)** | a569939b [병행 감시 원천 준비](evidence/parallel-monitor-draft-20261121/README.md) · [v1.215](evidence/review-a569939b/README.md) | 170/170·기존581/721 원문 일치, 독립파일대조14충족. 저장13/13·첫163파일 압축보존 수용, SQL 실제실행은 미검증. 과거 종결 일괄 면제 불허·P0 기존 기준 유지, 다음은 새SQL 격리 검증/P0 파일 후보 |
| **최근 개발 결과(로컬 범위 수용)** | e7d48c5e·5a5b395b [W4·W6 보완](evidence/weekend-local-fix-20261121/README.md) · [v1.214](evidence/review-5a5b395b/README.md) | R1 5/5·R2 6/6 연결 수용. 보완721·원본581·N03 19·앞 총괄30 블롭 일치. 주문 누락 미확정·실제rc/JSON/판정 계약, 정상 통합은 승인 대기5. 시험 결함2·총괄 소수 문자열 대조 오류/보충은 별도 보존, 기존 시험 재실행 없음 |
| **최근 개발 결과(로컬 범위 수용)** | [W1~W6 후보](evidence/weekend-local-20261120/README.md) · [v1.213 검토](evidence/review-838029ab/README.md) | 보존38사례 연결, W4/W6 당시 공백은v1.214에서 종결. 원문180누락+2바이트 차이 보충 후기존 체크섬603항목 일치. 운영 설치 승인은 아님 |
| **최근 개발 결과(460차 로컬 범위 검토)** | [사용량 조사](evidence/dec-usage-resume-20261120/README.md) · [읽기 승인 묶음](evidence/dec-read-approval-bundle-20261120/README.md) · [시작 인수표](evidence/dec-parallel-start-acceptance-20261120/README.md) | v1.211: 로컬13조건·새README3목록/앞 총괄8항목·원문36블롭 확인. 자료 연결 방향 수용, 비용 보완/복구판/registry-3/기존SID203 정정 우선. 실제 사용률 관측은 미완료, d95c7a84는 예약 보고값. 신규 제품·PG·운영 없음 |
| **최근 개발 결과(고정 출처 수용)** | 449차 cd8bd76f [D81D4R](evidence/d81d4r-20261120/README.md) · 제출a9c7e5a9 | v1.200에서 기록 실패·판정기 두 공백 종결. 새42/42·앞 총괄24/24, 독립31대조·반례15 성공. 판정기26/26·가짜 SSH21/21·U0 연결21/21 수용. U변수·U0만 변경, 제품d81c3f2f와 기존 검증 연결. 운영/실제 생성은 승인 전 |
| **직전 개발 결과(로컬 범위 수용)** | 448차 [D81D4 backend 전용 블록](evidence/d81d4-20261120/README.md) | 9블록·V96·관문4판 방향과 보수적 비용 원천 기준 수용. 제출74/74·압축15,107/15,107, r3 201/0·실행 틀30/30 연결. 당시 보류한 두 공백은449차로 종결, 옛 블록을 새 실행 출처로 쓰지 않음 |
| **최근 개발 결과(범위 수용)** | 447차 보충20104a69 · 초안7c62a7db [근거](evidence/dec-deploy-draft-d81-20261119/README.md) | 원문355/355 보존 완결·초안20/20 일치, 관문 대역11건은 판정/종료값 범위 수용. JARN895→898·이미지 대응은 저장 근거로 채우고 실제 상태는 새 U0에서 재대조 |
| **최근 운영 읽기(수용)** | 1df256c7 [N03 11-22 22:00](evidence/n03-1122-2200/README.md) | 서버22:14:17~20·1회rc0·표준오류0·18/18·원문4 서버 해시 일치. 🟢 ERROR0·기존BLAST 뒤처짐12·CryptoPanic403 미완료23. frontend 재관측(9d7f123a·재시작0), 낮의 미확인과 구분. SID203 CREATED/20,200·주문0은 보고 값 |
| **이전 운영 읽기(범위 수용)** | c8c1502b·51675346 [N03 11-22 10:00·장부](evidence/n03-1122-1000/README.md) | 서버10:14:18·1회rc0·18/18·원문4 서버 해시 일치. 🔴 미분류2(보조 뉴스 reset)·통신8·BLAST4/4·뒤처짐12. 장부 L4 차이0. frontend SSH 종료로 미확인·stderr 파일 미보존을 유지. SID203 CREATED/20,200·주문0 |
| **이전 운영 읽기(수용)** | 40a2fda5 [N03 11-21 22:00](evidence/n03-1121-2200/README.md) | 서버22:14:26~29 표지·1회rc0·17/17·원문4서버 해시 일치. 🟢 ERROR0·기존BLAST 뒤처짐12·CryptoPanic403 미완료24. SID203 CREATED/20,200·주문0은 보고 값, 새 장부 없음 |
| **최근 운영 읽기(수용)** | 3086375c [N03 11-21 10:00·장부](evidence/n03-1121-1000/README.md) | 서버10:14:20~24 표지·1회 rc0·19/19·원문4서버 해시 일치. 🔴 미분류2(보조 뉴스 Connection reset)·전체 ERROR22·CryptoPanic403 미완료23. SID203 CREATED/20,200·주문0·장부 차이0은 보고/장부 값 |
| **최근 운영 읽기(수용)** | 838029ab [N03 11-20 22:00](evidence/n03-1120-2200/README.md) | 서버37~40초 표지·1회rc0·17/17·원문4서버 해시 일치. 🟢 ERROR0·기존BLAST 뒤처짐12·CryptoPanic403 미완료24. SID203 CREATED/20,200·주문0은 보고 값, 직접DB/연속감시 아님 |
| **최근 운영 읽기(450차 수용)** | [N03 11-19 22:00](evidence/n03-1119-2200/README.md) · [11-20 10:00·09:30 장부](evidence/n03-1120-1000/README.md) | 제출b428b44a. 목록17/17·19/19·앞 총괄25/25, 64파일 바이트 일치·독립33대조 성공. 두 회차 rc0·해시 일치. 22:00 🟢·자체 전송 성공 기록, 10:00 🔴 미분류 뉴스3(전체 ERROR23). SID203 CREATED/20,200·주문0·장부 차이0은 보고 값 |
| **최근 개발 결과(로컬 범위 수용)** | 452차09f6bd4a [성적표 원천 v2·변환](evidence/dec-scorecard-source-v2-20261120/README.md) · [등록표 v3·P7 v6](evidence/dec-registry-v3-p7v6-20261120/README.md) | 목록37/37·65/65·앞 총괄6/6, 113파일 일치. 보존27/27·29/29·영향260/260 연결. v1.203의 새 반례/대조8건으로 확정 원가/정정·시계 축·미래 기준·F3 단독 통과 공백 확인. 운영 사용/추가 읽기는 보완 뒤 별도 승인 |
| **최근 개발결과(조사·방향 수용)** | 451차95a93293 [as-of 계약](evidence/dec-scorecard-asof-20261120/README.md)·[병행 등록표 초안](evidence/dec-parallel-registry-20261120/README.md) | 새3/3·3/3·앞 총괄6/6·19파일 일치, 독립 파일 대조13건성공. 원본 예시6/6·4/4는 좁은 범위만 연결. 추가 반례/대조8건으로 시간 귀속·기초0·등록 누락/기준 시각 공백 확인. 운영 계약 확정 전 보완 |
| **최근 개발 결과(로컬 범위 수용)** | 453차43d729db [성적표 원천 v3/v4](evidence/dec-scorecard-source-v3-20261120/README.md) · [P7 v7/F3](evidence/dec-registry-p7v7-20261120/README.md) · [읽기 검토안](evidence/dec-read-plan-20261120/README.md) | 목록11/11·6/6·6/6·앞 총괄11/11, 38파일 일치·독립20대조 성공. 보존24/24·12/12·파서8/8 연결. 새 파일/정적 반례·대조10건에 따라 SQL 선행 게이트와 남은 파일 경계 보완. 운영 읽기/사용 승인 전 |
| **459차결과(로컬 범위 수용)** | 2ff6982c [조립기 기록 확정 보완](evidence/dec-collect-assembler-commit-20261120/README.md) | v1.210: 36/36·앞 총괄18/18·16조건 확인, F1 종결. 보존 첫3/3·정상9파일 동일·읽기 전용 verify 정상만 통과 연결. 소비는ff854934의 verify 필수. 기존 시험·PG·빌드·운영 없음 |
| **458차 결과(부분 수용)** | a926727c [계약 보충](evidence/dec-collect-contract-supp-20261120/README.md) · [파일 조립기](evidence/dec-collect-assembler-20261120/README.md) | v1.209: 108파일 일치·보존7/7과 계약 보충 수용. 총괄16조건 확인 중 체크섬 쓰기 실패 때 종료42·bundle 성공0이 남는 F1 재현. 조립기 최종 수용/다음 단계 사용은 보완 뒤. 첫4/7 원문 미보존 구분, PG·회귀·빌드·운영 없음 |
| **457차 결과(로컬 범위 수용)** | 73c23938 [F3 v9](evidence/dec-f3-v9-20261120/README.md) · [수집 계약](evidence/dec-collect-contract-20261120/README.md) | v1.208: 목록3개17항목 일치·독립15대조 성공. F3 13/13 연결·예외5개를 사유 있는 불통과로 보완 수용. 수집 계약 방향 수용, P7 5단계와 C0~C6 구분·시계 표본 적용 범위 보충. PG·회귀·빌드·운영 접속 없음 |
| 456차 결과(로컬 범위 수용) | 456차170395d3 [성적표 S1/S2](evidence/dec-scorecard-source-v4-20261120/README.md) · [P7 v8/F3 v8](evidence/dec-registry-p7v8-20261120/README.md) · [출처 표](evidence/dec-read-source-20261120/README.md) | v1.207: 보존8/8·15/15 연결. 목록10개205항목 일치·독립25대조 성공, v3 원문44개·보존 속성 포함. 성적표/P7/출처 수용, F3의 잘못된 타입5개는 예외로 종료해 구조화된 불통과만 보완. PG·제품 시험·운영 접속 없음 |
| **직전 개발 결과(로컬 범위 수용)** | 455차 [읽기 게이트 v3 R3](evidence/dec-read-gate-v3-20261120/README.md), 170395d3에 원문 고정 SQL9818db54·파서0f6fe827 | v1.206: 목록44/44·파일 대조24성공.R3는 등록 밖 종결 주문/CLOSED 포지션도 금액 전 STOP.격리 PG 기록3PASS/1FAIL 유지, A_V3의 D.detected_at 기본값 차이만 확인한 정상 원천 보충 비교 수용. 원문 보존은456차에서 완결 |
| **직전 개발 결과(부분 수용)** | 454차 [읽기 게이트 v2](evidence/dec-read-gate-v2-20261120/README.md), 170395d3에 원문 고정 SQL f5ffdb06·파서2a114fa9 | v1.205: 목록106/106·속성 파일·앞 총괄7/7, 독립26대조 성공. R1/R2·등록 원천 전체 조회·PG11판정 수용(거절9개 금액0행). 당시 R3 면제 후속은455차로 종결.K 정상 추가 실행 출력 미보존 정정과 원문은 유지 |
| 최신 총괄 판단 | [v1.223 N03 수용/후속](evidence/review-8861a3da/README.md) · [v1.218 일정·예산](evidence/dec-launch-order-20261123/README.md) | v1.222 문서/당시 회수 행은00b40316으로 이미 보존. 10:36 상태 읽기는v1.217 원문/창과 나머지 조건 그대로, 11-24 배포/복구·계좌 읽기 묶음 준비 지속. 배포·배정/생성/시작은 별도 승인 |
| **최근 개발 결과(로컬 범위 수용·보존 완결)** | 446차 27cffb99 [최종 통합 d81c3f2f](evidence/dec-final-abc-20261119/README.md) · 보충20104a69 | 이식7 patch-id 일치. LW7/7·RL 한도 거절3/3·고정 매수 요약23/23 수용, 나머지 직접 영향/동일 입력 PG 연결. 회귀1,867=성공1,773·실패0·건너뜀94, LF jar JARM33a06f0e·운영 대비 변경35/추가3. 기존 실패와 정정 기록은 보존 |
| 직전 개발 제출(v1.196 범위 수용) | 445차 e97ca31b [통합](evidence/dec-integ-abc-20261119/README.md) · [N3 구판](evidence/dec-n3-oldbinary-20261119/README.md) · [SQL v3](evidence/dec-predeploy-parity-20261119/README.md) · [매수 요약](evidence/dec-real-buy-summary-20261119/README.md) | 60df3437 회귀 실패1 보존, 재진입·매수 요약 최종 포함 |
| **최근 개발 결과(일부 범위 수용)** | 443차 [비용 기준 후보](evidence/dec-costbasis-20261119/README.md) · [성적표 v3](evidence/dec-scorecard-v3-20261119/README.md) · [포함표](evidence/dec-inclusion-20261119/README.md) · [N03 22:00 회수](evidence/n03-1118-2200/README.md) | 후보 b861bdf9(로컬): 같은 PG 시험 기점 15/48 → 후보 48/48(XML1/1), 영향 H2 214/215→고정물 뒤 13/13, PG 4클래스 35/35. 성적표 v2 red 2/2 → v3 60/60·변형14/14. 시험 원문 두 가지 test-only 커밋·원격 보존 |
| 최근 개발 결과(로컬 범위 수용) | 442차 **16595682** [손익 정의 영향](evidence/dec-pnl-definition-20261119/README.md) · [성적표 v2](evidence/dec-scorecard-v2-20261118/README.md) · [금액/BTC PG](evidence/dec-amtbtc-pg-20261119/README.md) · [최소 알림](evidence/dec-min-alert-20261119/README.md) · [운용안](evidence/dec-ops-plan-20261119/README.md) | 각 PG1/1·성적표52/52/변형10·알림 XML8개81성공. 조사/후보 수용, 성적표 실제 평가 사용은 잔여 보완·출처 연결 뒤 |
| 최근 개발 결과(로컬 범위 수용) | 441차 f14ff757 [금액/BTC](evidence/dec-amtbtc-20261118/README.md) · [매도 PG](evidence/dec-pg-sell-20261118/README.md) · [성적표](evidence/dec-scorecard-20261118/README.md) | 금액/BTC·매도 PG 범위 수용, 성적표는 시제품 제출만 수용하고 판정 도구 사용은 보완 뒤 |
| 앞 개발 결과(로컬 범위 수용) | 440차 acd420df [P7 v5](evidence/dec-reconcile-v5-20261118/README.md) | 시계 축 263/263·변형12/12 연결, 운영 앱/거래소 축 관계 미확인 입력은 보류 유지 |
| 수용된 최근 개발 결과 | 439차 [격리 PG 현금흐름](evidence/dec-pg-cashflow-20261118/README.md) · [모드+쿨다운 통합](evidence/dec-modecd-20261118/README.md) | 0e1d2a02 실제 엔진 LIVE·DYNAMIC 예약→부분 체결→취소 환급·정정3·반복·거래0 대조 30/30, 조정 잔차 0. DB−수집기 시계 +1.37~1.50초·앱 시각 축 거짓 이상 재현. 통합 ac52715e 12클래스 101 성공 |
| 앞 개발 결과(로컬 범위 수용) | 438차 [P7 v4 U1~U3](evidence/dec-reconcile-v4-20261118/README.md) · [PAPER9 11-19 제안](evidence/ab-create-v424-20261119/README.md) | v3 red 109중12실패→v4 109/109, 기존94 판정 동일, 새 변형11/11. 11-19 단계/배치 날짜 차분·좁은 시험15/5/6. PG·실제 생성 없음 |
| 직전 개발 결과(로컬 범위 수용) | 437차 [P7 v3](evidence/dec-reconcile-v3-20261118/README.md) | **294645f1** 커밋·푸시(230파일 블롭 일치). 207/207·저장87입력 일치/CLI7 연결, 합성 메타데이터 |
| 기존 도구 수용 | 434차 [배치 보완 §5](evidence/ab-create-v424-20261118/README.md) | e0119f0a 원격 참조 일치. 배치57fefb0f·WSL8/8·기존6/6. 실제 배치/생성/SSH 변경 없음 |
| 이전 SSH/날짜판 | 433차 [SSH v2](evidence/sshfix-20261118/README.md) · [A/B v4.2.4](evidence/ab-create-v424-20261118/README.md) · [N03](evidence/n03-1117-2200/README.md) | dd50e906. 날짜/C/T0·SSH 관문 수용, 배치 기록은434차에서 보완 수용 |
| 이전 조사(로컬 범위 수용) | 436차 [원문 연결·P7 v2·쿨다운/알림/성적표](evidence/dec-reconcile-20261118/README.md) | c2a09f9c. XML48/8/53성공, P7 저장35입력 일치·추가 반례7개로 보완 전 |
| 운영 반영(수용) | [427차 결과](evidence/v172run-20261116/README.md) | backend0e1d2a02/2c5d8427·V96·frontend9d7f123a. U2 rc1·U3 지연 편차 보존 |

### 445차 결과 — 회귀 원인·N3 구판 실조회·SQL v3 대조·REAL 매수 요약 후보 (v1.196 범위 수용)

- **회귀 원인**: 60df3437 전체 회귀 실패1(`DailySma20 reentersAfterClose`)은 A 단독 24/24·C 단독 23/24로 C 계약(원천 없는 청산 = 판정 불가)과 준비 데이터의 충돌이다. 시험 전용 `fixture/dailysma20-reentry-60df3437` **09fa2d1c**(시험 1파일)는 확정 매수·매도 원천을 두고 기존 단언을 유지해 24/24. 60df3437 불변. [근거](evidence/dec-integ-abc-20261119/README.md)
- **추가 발견**: 회귀에서 건너뛴 `LiveLossWindowPgTest`가 C 단독·통합에서1/7(운영 기점7/7). 매수 원천 없는 준비 데이터가 원인이며 v1.196에서 해당 시험 보정·건너뜀 중 C 영향 PG 선별을 승인했다. 원가 불명 입력은 계속 신규 진입을 막는다.
- **N3**: 0e1d2a02·b5cd1d0d 실제 바이너리가 ENTRY_REJECTED 1행에서 서킷 브레이커·손실 냉각·LIVE 화면·목록 조회에 실패한다(NULL 대조는 정상). 같은 DB에서 3판은 OK, 4판은 STOP_INCOMPATIBLE이며 원래 값은 불변. [근거](evidence/dec-n3-oldbinary-20261119/README.md)
- **SQL v3 ↔ 제품**: 전역 30일 판정 불가/손실 합·세션 입력 범위·최신순·NULL/확정 0·해제·빈 청산·가동 전 범위가 **96/96** 일치한다. [근거](evidence/dec-predeploy-parity-20261119/README.md)
- **REAL 매수 요약 후보** `candidate/real-buy-summary-60df3437` **69c81c3d**(+596ed4b0 교차 시험 도우미 1줄): 커밋된 체결 증가분만 기존 버퍼에 적재한다. 기점 18/23 실패 → 23/23. 영향 H2 93/93, PG AbcCross 19/19 등 통과. 60df3437에는 넣지 않았다. [근거](evidence/dec-real-buy-summary-20261119/README.md)

### 444차 결과 — 비용 기준 두 경계·원문 보존 (v1.193 범위 수용)

- **비용 경계 후보** `candidate/cost-basis-boundary-b861bdf9` **32d5dafd**(b861bdf9 기점, 로컬 — 원격 올리기는 권한 검사 거절로 미실행): 새 PG 시험 `CostBasisBoundaryPgTest`를 먼저 커밋, 기점 **39/54**(실패15 = 원천 없는 청산·매도 수수료 NULL) → **59/59**. 매도 대금/수수료/수량 NULL은 합에 0으로 넣지 않고 판정 불가, 주문 원천 없는 청산은 저장 손익 대신 판정 불가, 무거래 확정(체결0 확정 취소·DYNAMIC 예약 거절 빈 슬롯 `ENTRY_REJECTED` 새 표시)만 예외. 확정 원천 복구 뒤 다음 조회에서 자동 해제. 영향 H2 29클래스 **215/215**, PG 5클래스 **36/36**(기존 48단언 포함). 고정물 4클래스에 같은 손익 확정 주문 원천. 해제 범위표·배포 전 읽기 v2(제품 조회문 기계 추출, 로컬 문법만). [비용 경계](evidence/dec-costbasis-boundary-20261119/README.md)
- **원문 보존 보충:** 커밋 누락 실행 로그13개를 바이트 그대로 강제 추가(목록 해시13/13·저장 blob 13/13 일치), 성적표 `.pyc` 제외 목록 `SHA256SUMS.submitted`(74) 별도. 과거 목록 보존.
- **v1.193 판정:** 두 비용 경계/로그13개 보충 수용, 독립482대조 성공·실패0. 새 표시의 제한된 로컬 기록은 허용하고 NULL 매수 수량 무거래 판정·성과 분모·구판 열거값 호환성은 보완한다. 원격 보존 허용 유지, 11-19 PAPER9 날짜 파일은 미승인 만료. [지시](evidence/review-9687b751/README.md)

### v1.192 — 443차 검토·비용 후보 두 경계 보완 지시

- f55f5af0의 N03 10:13:09 읽기 수용(목록23/23·커밋24파일 일치). 미분류3건은 뉴스3건, Claude 오류는 별도다. 추가 착수 확인 없이 비용 후보 후속을 계속한다. [보충](evidence/review-f55f5af0/README.md)

- 고정0bc5d295의 로컬 목록 해시는 일치. 독립429성공·커밋 범위3불일치(실행 로그13개·파생 캐시1개). 비용 후보의 원천 없는 청산/매도 수수료 NULL 경계를 확인해 PG 보완을 지시했다. 성적표 v3·원문 시험 고정은 수용, A+B+C 로컬 통합 방향과 후보 원격 보존 허용. 운영/실제 생성 별도. [판정/지시](evidence/review-0bc5d295/README.md)

### 443차 결과 — 비용 기준 후보·성적표 v3·시험 원문 고정·N03 (일부 범위 수용)

- **비용 기준 후보** `candidate/cost-basis-risk-0e1d2a02` **b861bdf9**(0e1d2a02 기점, 로컬): 회귀 시험을 먼저 커밋했다(기점 실패 33·통과 15). 손실 합 SQL 2개는 포지션별 확정 매수 단가(대금+매수 수수료 ÷ 수량)를 매도 수량만큼 배분한다. 연속 손실은 주문 원천의 비용 기준으로 바꿨다. LIVE_ALIGNED `riskPnl`은 비용 기준이 되어 R5 관례가 바뀐다. 원가 미상·팬텀은 신규 진입만 막는 **판정 불가**이며, 정지나 청산은 하지 않는다. 같은 시험으로 +1→−2.75, −103.70→−107.45, 0 경계, 연속 1/2회와 이익 끊김, 일/주/월 창, 부분 매도·정정·반복·롤백을 확인했고 후보는 48/48이다. 열린 판단은 판정 불가 해제 경로(30일 전면 차단 가능)와 기존 0.01% 손실률 해상도다. [근거](evidence/dec-costbasis-20261119/README.md)
- **성적표 v3:** v2 원문에 두 반례 2/2 실패 재현 → 정산 시각 미상의 수수료·매수 대금은 알려진 부분 합 + 미확정, 매도<매수 시각은 rc2. 60/60·변형14/14. 월 귀속 출처안(누적 행 vs 이벤트, 최초 시각 귀속 + 정정 미확정 표시) 제출. [근거](evidence/dec-scorecard-v3-20261119/README.md)
- **시험 원문 고정:** 손익 정의 PG `7750b547`(기점 0e1d2a02)·금액/BTC PG `d16ea176`(기점 aff357e2) test-only 커밋, 근거 사본과 블롭 해시 일치, 제품/빌드 입력은 각 기점과 같음. 두 가지와 dfe3b9f7 원격 보존. 실행 당시 사본 청정성의 사후 증명으로 쓰지 않는다.
- **정정:** 최소 알림 README "9클래스" → XML 8개(클래스 7, 중첩 2), 손익 정의 README LIVE_ALIGNED 평균가(체결가 S:1867)·C는 정적 함수 관측.
- **포함표:** A aff357e2·B dfe3b9f7·C b861bdf9를 로컬 사본(9cbbda62)에 쌓아 문자 충돌 0·patch-id 6/6 동일·컴파일 성공(시험 미실행). 필수 검증 순서 7단계 제안. [포함표](evidence/dec-inclusion-20261119/README.md)
- **N03:** 11-18 22:00 보고를 11-19 09:15:58 KST 회수(rc0, 🟢·ERROR0·새 P0 없음, DB는 보고 값). [근거](evidence/n03-1118-2200/README.md)

### v1.191 — 442차 검토와 비용 기준 보완 지시

- 고정16595682의 목록4/65/4/10·앞 총괄5개와 Git 블롭 일치, 독립328대조 성공. REAL 비용 뒤 손실 누락을 제품 보완 대상으로 판정했다. 비용 기준 독립 후보와 성적표 잔여2건·원문 고정/포함표를 지시했다. 최소 알림은 실제8클래스81성공이며 문서9클래스를 정정한다. [판정/지시](evidence/review-16595682/README.md)

## 최근 완료 기록

| 차수 | 결과·판정 | 근거 |
|---|---|---|
| 문서(11-19) | 설정 문구 감사: START_HERE에서 날짜별 상태 제거(현재 계획·인계만 기준), 사용자 graphify 스킬 강조 문구 완화. 제품·운영 변경 없음 | [시작 안내](START_HERE.md) |
| v1.192 / 443 | 비용 기준 후보 b861bdf9·성적표 v3·시험 원문 고정·N03 22:00 회수 | [후보](evidence/dec-costbasis-20261119/README.md) |
| v1.191 / 442 | 비용 기준 위험 보완 후보·성적표 잔여2건, PG/알림 로컬 범위 수용 | [검토](evidence/review-16595682/README.md) |
| 441·440 | 금액/BTC·매도 PG·P7 v5 로컬 범위 수용(상세 절은 정리, 근거 링크 유지) | [금액/BTC](evidence/dec-amtbtc-20261118/README.md) · [P7 v5](evidence/dec-reconcile-v5-20261118/README.md) |
| v1.190 / 441·440 | P7 v5·매도 PG·금액/BTC 로컬 범위 수용, 성적표 보완·손익 정의 영향 후속 | [검토](evidence/review-f14ff757/README.md) |
| v1.189 | 438·439차 수용·시계 축/독립 후보/성적표 후속 | [검토](evidence/review-87126a31/README.md) |
| 439 | 매수 PG 현금흐름·시계 축·모드+쿨다운 로컬 범위 수용 | [PG](evidence/dec-pg-cashflow-20261118/README.md) |
| 438 | P7 v4 세 경계·PAPER9 날짜 파일 범위 수용 | [P7 v4](evidence/dec-reconcile-v4-20261118/README.md) |
| v1.188 / 437 | P7 v3 로컬 범위 수용·추가 경계/PG·날짜 재제출 | [검토](evidence/review-p7v3-20261118/README.md) |
| v1.187 / 436 | 원문/조사·쿨다운 로컬 범위 수용, P7 보완과다음 후보/성적표 | [검토](evidence/review-c2a09f9c/README.md) |
| v1.186 / 435 | 조사·모드 후보 로컬 범위 수용, 병행 대조/원본 연결 후속 | [검토](evidence/review-76387b25/README.md) |
| v1.185 | DYNAMIC 초안 정정·병행 점검/장부 전제 | [검토](evidence/review-dec-dynamic-20261118/README.md) |
| v1.184 | 12월 소액 실전·다이나믹 수익성 관측 준비 | [운용 준비](DECEMBER_SMALL_LIVE_PLAN.md) |
| v1.183 / 434 | 배치57fefb0f 수용·도구 보완 완료 | [review-e0119f0a](evidence/review-e0119f0a/README.md) |

## 마지막 운영 읽기와 인계

최근 승인된 상태 읽기는 **11-23 PRE0 10:36:26~27·read 10:36:37~40 KST(PC)**이며 [v1.224](evidence/review-6c8111f9/README.md)에서 수행 수용·post20 유지다. 최근 실제 운영 호출 기록은 **13:07:50~13:08:05 KST(PC) A1 미승인12호출**이며 [v1.225](evidence/review-a1-incident-20261123/README.md)에 사건으로 보존한다. 사건 기록을 정상 관측/수집 성공으로 소비하지 않는다. 보고/장부 금액·시계 표지·연속 감시는 구분하며 다음N03은11-23 22:00 회차다. 지난 공백·실패는 고정 근거에 보존한다.

## 이력 보존과 갱신

- [분리 직전 전체 원문](PROGRESS_ARCHIVE_20261112.md)에397차를 포함한3,483줄을 보존했다. 앞 판정의 상세는 각 고정 evidence/커밋에서 찾는다.
- 그보다 이른 기록은 [old_progress](old_progress.md), [CHANGELOG](CHANGELOG.md)를 날짜·키워드로 찾는다.
- 새 결과는 최근 **5건 이내**의 짧은 요약/링크만 둔다. 개발 차수와 총괄 차수는 기존 번호를 잇고 실제 시각·미관측·제출/수용을 구분한다.
