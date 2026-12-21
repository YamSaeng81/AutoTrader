# 현재 인계

**12-21 13:34 KST 후속 개발 Wave 1~3 로컬 완결 및 운영 DB 실측 2건 완료 (`73b23680 → HEAD`, 로컬 커밋·미배포·운영 변경 0):**
- **운영 DB 실측 2건 (13:20 KST, 읽기 전용):** ① FD17 전략 키 사용 현황(`usage-readonly.txt`): 보호 66세션=`CMI_V2`(22)·`MTF_MOMENTUM`(22)·`MTF_MOMENTUM_CLOSED`(22) 확정, 2차 삭제 가능 후보 `COMPOSITE_MTF_BTC_STRICT`(4개월 정지)·`H4_SQUEEZE_BREAKOUT`(로그 0)·`TEST_TIMED`(0) 확인, `COMPOSITE_MOMENTUM_ICHIMOKU`(RUNNING 2)·`MTF_MOMENTUM_CLOSED`(보호 66) 삭제 불가 확정. ② FD07 V103 롤백 호환성(`compat-readonly.txt`): `V103`/실패 0, `exit_reason` 비호환 0, 미결·불일치·잔액오차 0, 활성 세션(`real_running=2`, `running=31`, `open=3`)·구버전 `applied_missing=1517`로 정상 `STOP_ACTIVE_STATE`.
- **Wave 3A FD09·FD12 (`13d4398a` + G9 `git grep` 2.6s 최적화):** `verify_release_gate.ps1`에 G8(49개 PS1 BOM·파서·`$OutputEncoding` 금지·FD08/FD07 자가시험, 1.3s)·G9(36,547 추적 파일 금지 산출물·민감정보·셸 Git LF, 2.6s) 추가 + `ENGINE_CONTRACT_SPEC_FD12.md` 계약 명세 + `Fd12EngineContractParityTest` 포함 Java 패리티 **39/39 PASS**. [증적](evidence/fd09-fd12-gate-contract-20261221/README.md)
- **Wave 3B FD13 4차 FE (`d7778130`):** `DecisionEvidenceCard` 지연 로드 UI를 LIVE·DYNAMIC(`REAL→DYNAMIC`/`PAPER→DYN_PAPER`)·PAPER 상세 3화면에 연결(보호 `#522..587` 0요청 차단, 출처 4종 배지, `NO_SAMPLES` 표본 없음 분리), `npm test` **198/198 PASS** · `tsc` 0오류 · `next build` 성공. [증적](evidence/fd13-fe-decision-evidence-20261221/README.md)
- **Wave 1·2 (`aaf08bcf`·`81ccacae`·`382cad95`·`1430ac9b`):** FD08 공용 실행 경계 가드(`ops_exec_guard.ps1`/`.sh`, 23/23), FD17 1차(27키 정리·`check_strategy_usage_readonly.ps1` BOM stdin 수정 포함), FD07(`ExitReasonAttributeConverter`·V103 롤백 게이트), FD13 3차(`GET /api/v1/logs/decision-evidence`, 11/11). Java 7스위트 **58/58** + 패리티 **39/39** PASS. 운영 서버(`be4701d5`, `LIVE #217`·`DYNAMIC #96`) 미변경 유지.

**12-21 12:43 KST 전향 모의 1주 차 통합 리포트 확인 (1-SSH 읽기 전용 `report_forward_weekly_prod.ps1`, `ROLLBACK`):**
- **H1 A/B 9쌍 (`#607..624`, T0 12-15 08:29):** 18/18 `RUNNING`. `KRW-SOL × MTF_BTC` 양 군 동일 1건 청산(`+2.007%`, `+160,595원`). `KRW-SOL` 3전략 모두 ON 군은 `ENTRY_FILTER` 각 1회 차단(`ef_blocks=1`), OFF 군은 3세션 매수 보유(미실현 손실) → 합산 에쿼티 ON `+160,595원(+0.18%)` vs OFF `-521,153원(-0.58%)`(표본 극소, 판정은 12주·60건 이후).
- **Arm B vs Arm C (`#625..633`, T0_VT 12-15 12:58):** 9/9 vs 9/9 `RUNNING`. `KRW-SOL × MTF_BTC` 수익률 `+2.007%` 일치, VT 2.5% 비중 축소 최초 실증(Arm B `8,000,000원` vs Arm C `6,562,400원`, `scaled_down_entries=1`). 가드 G8 `deadline_late=0`, `expired=0`(총 1,296/1,305 로그).
- **Alpha #6 (`#634..637`, T0 12-16 22:52):** 4/4 `RUNNING`, H4 `927봉` 4/4 PASS(`~12-21 09:00 KST`). 거래·열린포지션 0, 최근 15건 전원 `HOLD`(`BTC H4 EMA180 하락 레짐 진입 차단`). 실거래 `LIVE #217`·`DYNAMIC #96` `RUNNING`. [원문](evidence/forward-weekly-report-20261221.txt) · [사전검증](evidence/forward-weekly-preflight-20261221/README.md)
- **로컬 정리:** `EntryPriorityRoundsTest` 날짜 의존 실패 1건을 테스트 시계 고정(`Clock.fixed`, 프로덕션 0변경)으로 해소(10/10 PASS), `report_forward_weekly_prod.ps1` UTF-8 BOM 보정 완료.

**12-21 10:13 KST 헬스 오탐 개선 배포 완료 (`4a1f090e → be4701d5`, 사용자 승인·실행, compose `0c098dbe…c5c8` 불변):**
- 상태 점검만 3회 실패하고 최근 90초 안에 공개 시세 REST 200 또는 실제 WS 틱이 있으면 DOWN 선언 보류(DEGRADED + 신규 진입 보류, 구간당 알림 1회), 실패 시 점검 연결 재생성. 모든 시세 경로가 멈추면 종전대로 DOWN. web-api 1,973건 실패 1(기존 날짜 의존). [판정·구현](evidence/exchange-health-false-positive-20261221/README.md)
- 사후 10:13 점검: HEAD `be4701d5`, UP, `LIVE #217`·`DYNAMIC #96` `RUNNING`(**#96 새 started_at `2026-12-21 09:38:50 KST`**), 보유·미결·정산대기 0, 장애 알림 0건. 증분 배포 기본 `BaseCommit=be4701d5`.

**12-21 09:34 KST 주말 점검 (사용자 `verify_prod_health_readonly.ps1 -Hours 80`, 읽기 전용):**
- **12-21 03:45 업비트 시세 장애 재발 → 새 판정 첫 실동작:** `EXCHANGE_DOWN` 03:45 → `LIVE #217`(무노출) **보류로 `RUNNING` 유지** · `DYNAMIC #96`(12-20 23:05 매수 보유, 노출) **비상정지·청산**(03:45:17, SELL FILLED) → 03:47 UP·보류 해제. 알림 `EXCHANGE_OUTAGE_HOLD` 2(LIVE/DYNAMIC 처리 결과)·`_RELEASED` 3·`DYN_EMERGENCY` 1. 실자금 보유·미결·정산대기 0. **09:38 로그 판정: 시세 계열 장애가 아닌 상태 점검 단독 실패(오탐)** — 같은 구간 캔들 REST 수집·주문 API 정상. [오탐 판정](evidence/exchange-health-false-positive-20261221/README.md)
- **#96 주말 성과:** 매수·매도 각 2건 체결, 청산 2건 실현 +76 KRW, 가용 10,067.54원. **사용자가 12-21 오전 재개**(새 started_at은 다음 읽기에서 기록). 개선 후보(DOWN 전 교차 확인 등)는 사용자 결정 대기.
- **#217:** `started_at 2026-12-18 10:42:50 KST` → 56일 기간 끝 `2027-02-12 10:42:50 KST`. 80시간 주문 0건, 가용 20,200원.
- **FD05 활성화 확인 종료:** 12-18~21 08:30 `SCHEDULED OK` 4건, `BRIEFING_DAILY` 12건, `WATCHDOG_ALERT` 0건. 백업 12-17~20 매일 생성(보존 8개), 디스크 50%. 모의 A/B 9+9·Arm C 9·Alpha #6 4 RUNNING, 보호 63/3 불변.
- **`DYNAMIC #95` 기록 정정:** 12-17 17:10:47 재시작 → 12-18 10:19:50 `EMERGENCY_STOPPED`는 **사용자 직접 조작**(12-21 확인). 그 사이 거래 없음(가용 9,398.09 불변).

**12-18 11:07 KST 실거래 재개·FD05 활성화 완료 (사용자 승인 A·B·C 실행, 읽기 전용 점검 PASS) — [유지보수 창 기록](evidence/maintenance-window-20261218/README.md):**
- **배포(A):** `2c6ec2ce → 4a1f090e`(Flyway V103 유지), backend PID1 java, 외부 노출은 frontend `:3000`만.
- **새 세션(B):** `LIVE #217`(`DAILY_SMA20`/KRW-BTC/H1/20,200원)·`DYNAMIC #96`(`CMI_V2`/H1/10,000원/REAL/최대 10종목) 생성 → `.env` `TRIAL_COST_CAP_MEMBERS`에 `LIVE:217,DYNAMIC:96` 추가 → FD05 재기동에 묶어 적용 → 사용자 화면 시작. 11:07 점검에서 둘 다 `RUNNING`, 보유·미결·정산대기 0. `#216/#95`는 `EMERGENCY_STOPPED` 보존. **#217의 56일 기간은 새 started_at부터**(정확한 시각은 다음 읽기에서 기록).
- **FD05(C):** Stage-C compose에 `SCHEDULED_JOB_WATCHDOG_ENABLED: "true"` 1줄(+1/-0) → **새 compose `0c098dbe…c5c8`**, 10:40:52 KST 워치독 기동(enabled=true). 11:07 점검 `WATCHDOG_ALERT` 0건. 롤백은 반드시 `docker-compose.prod.yml.stagec-56283f2b`에서. 증분 배포 기본값(`BaseCommit=4a1f090e`, `ExpectedComposeSha=0c098dbe…`) 동기화.
- **실행 중 정정:** FD05 스크립트 보완 때 들어간 bash `grep '\z'` 회귀(V103 확인에서 무음 exit 1)를 `8ab7b899`로 수정, 실행 예시의 `powershell -File @()` 형식 정정. 두 실패 모두 서버 무변경.
- **사후 확인:** 워치독 감지 로그(`[Watchdog].*key=`, 최근 40분) 0건, 시험 비용 한도 잔액 정상(사용자 화면 확인). **남은 확인:** 내일 05:00 `BRIEFING_DAILY`·08:30 `SCHEDULED OK` 뒤 워치독 무경보.

**12-18 실거래 재개 준비 (→ 11:07 실행 완료, 위 항목) — [유지보수 창 절차](evidence/maintenance-window-20261218/README.md):**
- **결정(사용자):** 실거래는 개선 배포 뒤 같은 파라미터의 새 LIVE·DYNAMIC 세션으로 재개, 판정 개선·B1·B2 구현, FD05 스크립트 보완(활성화는 compose 예외 승인 시).
- **구현·통합:** 브랜치 `claude/outage-hold-b1b2-fd05-20261218`(운영 계열 `2c6ec2ce` 후손, Flyway 변경 없음). W4 `842ab5c7` 시세 장애 DOWN 시 무노출(열린/청산중 포지션·미결 주문 없음) 실자금 세션은 `RUNNING` 유지 + 신규 진입 보류(메모리 관문, UP 복구 시 해제), 노출 세션은 종전대로 정지·청산, 조회 실패는 정지 + B2(세션별 `REQUIRES_NEW` 정지, 실패 시 `LIVE_EMERGENCY` 알림, LIVE 비상정지는 LIVE 주문만 취소). W5 `433e1d0b` B1(주문 폴링의 거래소 조회를 트랜잭션 밖으로, 반영은 주문별 잠금 트랜잭션). W6 `c6680c48` FD05 스크립트(세션 ID·기대 상태 필수 assert, 보호 세션 제외 집계, PID1 assert). PAPER 동작 0변경. [판정 개선](evidence/exchange-outage-hold-20261218/README.md) · [B1](evidence/b1-poll-active-orders-20261218/README.md)
- **시험:** web-api 전체 1,967건 실패 1(변경 전에도 재현되는 날짜 의존 `EntryPriorityRoundsTest`)·건너뜀 166.
- **남은 승인:** (A) 배포, (B) 새 세션 생성·`.env` `TRIAL_COST_CAP_MEMBERS` 추가·시작, (C) FD05 compose 예외. 권장 창: 배포 10:20 → 재기동② 11:20~11:40(또는 14:20 → 15:20~15:40).
- **정리:** 운영 계열 브랜치 fast-forward·push 완료, 낡은 백업 문서 삭제(커밋된 판의 앞부분과 동일), `LIMITED_LIVE_TEST_PLAN.md` 12-17 기준 갱신.

**12-17 17:08 KST 비상정지 원인 판정 완료 & Alpha #6 T0·900봉 확정 (사용자 읽기 전용 실행 2회) — [판정 기록](evidence/emergency-stop-20261217/README.md):**
- **원인: 업비트 시세 계열 일시 무응답(05:48:10~05:52:05 KST, 공지 없음).** 헬스 전용 연결·`UpbitRestClient` 캔들/ticker·WS 틱이 함께 멈췄고, 같은 시각 주문 API는 63ms로 정상. 헬스 `market/all` timeout 3회 → DOWN → `LIVE #216`(05:50:15)·`DYNAMIC #95`(05:50:16, 보유 `KRW-LIT` 시장가 청산 -4 KRW) 정지 → 05:52:45 UP. **`d2a10986`은 직접·간접 모두 배제**(Pong 무응답·429/5xx 재시도 0건, 실패는 전부 timeout, WS 재연결은 비상정지 경로가 실행).
- **Alpha #6 공식 `T0 = 2026-12-16 22:52:33 KST`**, `PAPER #634..637`(BTC/ETH/SOL/XRP, H4, 각 100만원, `RUNNING`), **H4 900봉 4/4 PASS**(`market_data_cache` 905봉) — [사전등록서](ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md).
- **재개는 사용자 결정 대기:** #216은 재시작 불가(새 LIVE 세션 + `TRIAL_COST_CAP_MEMBERS` 등록 필요), #95는 수동 재개 판단(가용 9,398 KRW). 원인은 외부·일시적이고 복구 확인됨.
- **결함 후보(구현 안 함):** 시세 장애와 주문 불가를 구분하지 않아 포지션 없는 #216까지 영구 종료됨. 시세 장애 시 포지션 없는 세션은 신규 진입 보류, 제한시험 "정지=종료" 규칙의 거래소 원인 예외 여부는 총괄 결정 사항.
- **스크립트 정정:** 진단·`report_alpha6_h4_forward_prod.ps1`의 H4 봉 조회를 `candle_data` → `market_data_cache`로 수정.

**12-17 오전 Claude 이어받기 (브랜치 `claude/emergency-stop-20261217`, `0a59b19a` 기반, 운영 접속 0회) — 진단 출력 대기:**
- **진단 스크립트 사전 검증·보정 완료:** `scripts/ops/diagnose_emergency_stop_readonly.ps1`은 SQL 열 오류가 나도 backend 로그 구간이 출력되도록 고쳤고, 텔레그램 12시간 전체(보호 `#522..587` 행·본문, `BRIEFING_DAILY` 본문 제외)를 보인다. INFO `거래소 상태 변경`·`연속 실패` 등 핵심 줄([5a])과 Alpha #6 4종목 H4 900봉 PASS/FAIL도 추가했다. **이 브랜치 판으로 실행할 것.** [사전 검증](evidence/emergency-stop-20261217/DIAGNOSE_SCRIPT_PREFLIGHT.md)
- **비상정지 코드 경로 판정표 준비:** 두 세션 동시 정지의 공통 경로는 `ExchangeHealthMonitor` 독립 REST `market/all` 3회 연속 실패 → `ExchangeDownEvent`이다. `d2a10986`(WS 60초 Ping/abort·공개 GET 재시도)은 이 실패 횟수를 직접 올리지 못한다(간접 경로만 가능). LIVE는 `EXCHANGE_DOWN`/`SESSION_STOP` 유형으로 알리므로 `LIVE_EMERGENCY` 0건은 정상이다. [코드 경로·판정표](evidence/emergency-stop-20261217/CODE_PATH_ANALYSIS.md)
- **재개 관련 고정 사실:** `LIVE #216`(`DAILY_SMA20`)은 제한시험 전략이라 거래소 복구 자동 재시작 대상이 아니고 수동 재시작도 거절된다(`LiveTradingService.java:195`, `:585`, `:631`). LIVE를 재개하려면 새 세션을 만들어야 한다. `DYNAMIC` 거래소 정지도 자동 재개하지 않는다. 자동 재시작 대상 목록은 메모리에만 있어 backend 재기동 시 사라진다.
- **FD05 활성화는 보류 권고:** `activate_fd05_watchdog_stagec_prod.ps1`은 Stage-C compose에 `SCHEDULED_JOB_WATCHDOG_ENABLED: "true"` 1줄을 넣고(SHA 변경) backend를 재생성한다. 이는 "Stage-C compose 무변경" 원칙과 충돌하므로 명시 예외 승인이 필요하다. 사후 확인이 `#216/#95` 상태와 PID1을 검증하지 않는다. [FD05 사전 검토](evidence/fd05-activation-preflight-20261217/README.md)
- **남은 일:** 사용자 진단 출력 → 원인 판정, Alpha #6 4세션 ID·`started_kst`(T0)·900봉 기록([사전등록서](ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md)). 공개 검색에서 12-17 새벽 업비트 점검 공지는 찾지 못했다(공지 부재가 원인 배제는 아님).

**12-17 08:05 KST 아침 읽기 전용 점검 (`2c6ec2ce` 운영 기준) — 실거래 `#216/#95` `05:50` 비상정지 원인 확인 최우선:**
- **🚨 실거래 `LIVE #216` (`DAILY_SMA20`) · `DYNAMIC #95` (`CMI_V2`) 모두 `EMERGENCY_STOPPED`:** `telegram_notification_log`에 `DYN_EMERGENCY` 1건(`2026-12-17 05:50 KST`). 열린/청산중 포지션 `0` · 미결/UNKNOWN 주문 `0` · 정산 대기 `0`으로 자금 잔여 없이 정리됨. **원인 규명 전 임의 재개 금지** — 먼저 `.\scripts\ops\diagnose_emergency_stop_readonly.ps1` 실행해 `05:35~06:05 KST` 백엔드 로그·텔레그램 원문(업비트 새벽 점검 vs 어젯밤 `UpbitWebSocketClient` 60초 Ping/abort 변경 영향 여부) 확인 필수.
- **Next Alpha #6 (`H4_TREND_EXPANSION`):** 운영 DB에 **4세션 `RUNNING`** 확인(세션 ID·`T0`·H4 900봉 충족 여부는 위 진단 스크립트 또는 `report_alpha6_h4_forward_prod.ps1`로 확인 후 [사전등록서](ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md)에 `T0` 기록 예정).
- **FD05 워치독 활성화 조건:** 오늘 `05:00 KST` `BRIEFING_DAILY` 3건(`success=t`) 축적 확인. `08:30` 자동 건전성 점검(`SCHEDULED OK`) 후 `09:10 KST` 이후(권장 `09:20~09:40`) `.\scripts\ops\activate_fd05_watchdog_stagec_prod.ps1` 실행 예정(단, `05:50` 비상정지 원인 규명 우선).
- **운영 기타:** `HEAD=2c6ec2ce`, Flyway V103, Stage-C compose `56283f2b…896a`, `/actuator/health` UP, 전향 모의 A/B `9+9` · Arm C `9` · 보호 66세션 `63 RUNNING / 3 STOPPED`, 백업 9개(`166M`) · 디스크 `50%`(`444G` 여유). 야간 백로그 B3·B4·B5 완료·운영 반영, B1(`OrderExecutionEngine`)·B2(`LiveTradingService.emergencyStopAll`)는 [감사 백로그](STABILITY_AUDIT_BACKLOG_20261216.md)에 상세 설계 보관(별도 승인 대기).

**12-16 22:15 2차 운영 증분 배포 완료 (`321ec068 → 99e88db3`, Flyway V103 · compose `56283f2b…896a` 유지) & 통합 읽기 전용 점검 PASS:**
- **운영 서버 현재 LIVE 기준은 `99e88db3`**(Flyway V103 · compose `56283f2b…896a` · N03 · `activate_fd05` · 실거래 `#216/#95` · 전향 A/B/C `#607..633` · 보호 `#522..587` 무변경 유지; 통합 1-SSH 점검 `verify_prod_health_readonly.ps1` `ROLLBACK` 정상, 백업 9개 `166M` · 디스크 `49%`/`447G` 여유 확인).
- **운영 반영 내역 (`321ec068 → 99e88db3`):** Alpha #6 (`H4_TREND_EXPANSION`) 2단계 `PAPER` 전용 격리 이식(`readiness=BLOCKED` 실자금 차단, 12/12 + 자본 모델 기준선 + `report_alpha6_h4_forward_prod.ps1`), FD16 2차 FE HMAC-SHA256 서명 세션(**배포 후 브라우저 1회 재로그인 필요**) 및 외부 링크 스킴 가드(`safeUrl.ts`), 보호 66세션 백엔드 `stop`/`stopAll` 409 차단, `UpbitWebSocketClient` 중복 재연결/half-open abort · `UpbitRestClient` 공개 GET 429/5xx 재시도, `BacktestJobService`·`AsyncConfig`·`GlobalExceptionHandler` `503 QUEUE_FULL`·`DataCollectionService`·`CsvExportService` 안정성 하드닝, 통합 1-SSH 점검(`verify_prod_health_readonly.ps1`), `verify_release_gate.ps1` `G1~G7B` 전원 PASS([최종 증적](evidence/release-gate-final-20261216.json) · [감사 백로그](STABILITY_AUDIT_BACKLOG_20261216.md)).

**12-16 14:52 운영 증분 배포(`f2e1e71d → 321ec068`, Flyway V103 · compose `56283f2b…896a` 유지) & FD16 백업 무결성 실측 PASS & Next Alpha #6 `PASS_HOLDOUT` 확정:**
- **FD16 운영 PostgreSQL 백업 무결성 실측 PASS (`verify_backup_integrity.ps1`):** `yhdeabba` 최신 백업 `backup_20261216_051130.sql.gz` (`173.5 MB`, SHA-256 `b9757ecf…dd87d0`, 39분 전 갱신, 보존 9개, `gzip -t` OK, `PostgreSQL database dump complete` 종료 마커 OK, 디스크 사용률 `49%` / `451G` 여유).
- **FD11 1~3차 풀스택 · Grafana 30패널 · FE 5대 관측 화면 완결 (`321ec068`):** `DataQualityObservabilityService`(60초 TTL 불변 캐시, 거래 입력 vs 참고용 뉴스 분리, 404 백로그·뉴스 24h) + 초경량 인메모리 Prometheus Gauge 4종(`DataQualityMetricsBinder`, DB 조회 0건) + Grafana 30패널(FD10 깨진 4제목 UTF-8 복구, 겹침 0) + `/admin/health-check` 3축 스트립·5대 관측 화면 상호 연결.
- **FD16 보안 · 24/7 안정성 · FD12 패리티 · FD09 릴리즈 게이트 (`321ec068`):** 백엔드 `ApiTokenAuthFilter` 상수시간 비교·`ReportController` 조회/PUT 마스킹 이중 방어, FE 공개 진입점(`:3000`) `/api/v1/*` 화이트리스트·`?`/`#` 재인코딩·쿠키/Location 제거·로그인 `timingSafeEqual`/속도제한·보안 헤더 3종, `core-engine` 수치 경계 P2 4건·`UpbitCandleCollector` 인터럽트 전파·`TelegramNotificationService` `ConcurrentLinkedQueue` 무복사 드레인, `EngineBehaviorParityTest`(Backtest/LIVE/PAPER 행위 패리티), `verify_release_gate.ps1` `G1~G7B` 전원 PASS(Python 176, FE 182, Java 4모듈).
- **Next Alpha #1~#10 완결 & Alpha #6 (`H4_TREND_EXPANSION`) 사상 최초 `PASS_HOLDOUT`:** Dev 7/7(`+472.8%`, 샤프 `2.22`, MDD `11.12%`, 2022 MDD `11.01%`, PF `5.80`) + 봉인 Holdout 6/6(`+33.76%`, 샤프 `1.04`, MDD `14.47%`, 64거래, PF `1.86`, 4종목·2년 전원 양수) 통과. 1단계 `strategy-lib/H4TrendExpansionStrategy.java`(전역 미등록, Python 1:1 교차 검증 완료) 및 승격 설계서([설계서](ALPHA6_H4_PROMOTION_DESIGN_20261216.md) · [10개 연구 비교](ALPHA_STUDIES_SUMMARY_20261216.md)) 완료.

**12-16 13:35 운영 증분 배포 완료 (`fdce61c5 → f2e1e71d`, Flyway V103 유지, compose `56283f2b…896a` 유지) & Next Alpha #3 드롭 확정 (`53da0470`):**
- **FD10 2차 핵심 5초 스케줄러 전용 풀 분리 (`f2e1e71d`):** 5초 안전망 4종(`reconcileClosingPositions`, `pollRestTickerFallback`, `reconcileDynamicClosingPositions`, `pollActiveOrders`)을 전용 `criticalTaskScheduler`(`poolSize=4`, `@Primary` 미사용으로 `@Async` 격리 유지)로 분리하고, `RuntimeMetricsBinder` 다중 빈 이름 조회 + `/api/v1/admin/health-check/runtime-metrics`의 `schedulerPools` 노출 반영.
- **FD05 2차 워치독 출처 보완 & 활성화 스크립트 준비:** `ScheduledJobWatchdogService`가 `trigger_source='SCHEDULED'`를 구분해 수동(`MANUAL`) OK가 08:30 예약 누락을 가리지 않도록 보완하고, 내일(12-17) 05:00/08:30 1일 축적 확인 후 `09:10` 이후 실행할 `scripts/ops/activate_fd05_watchdog_stagec_prod.ps1` 준비 완료. 워치독은 계속 기본 `OFF`, N03(`daily_check.sh`/`daily_checks.sql`) 0변경.
- **FD13 2차 회귀 계약 고정 (106/106 PASS):** 전향 A/B(`#607..633`)·N13 대조군·기존 66세션 보존을 위해 HOLD 덮어쓰기 엔진 변경은 보류하고, LIVE/PAPER/DYNAMIC/동등성 `wasExecuted`·`blockedReason` 회귀 테스트 추가 완료.
- **Next Alpha #3 (`D1 Donchian 20/10 + 변동성 타겟팅`, `53da0470`):** 개발 구간(`2021-01-01 ~ 2024-12-31`, 10종목 100% 커버리지)에서 6개 게이트 통과(거래 230건, Sharpe `1.75`, Net PF `3.56`, 스트레스 PF `3.43`, 전체 MDD `24.50%`, 상위 1종목 제외 PF `2.88`)했으나 **2022년 약세장 단독 MDD `20.79%`**(`≤ 20.0%` 기준 `+0.79%p` 초과)로 사전 등록 규율에 따라 홀드아웃 미개방·튜닝 없이 **`DROP_DEV`** 확정([사전등록서](D1_TREND_PREREG_20261216.md) · [근거](evidence/d1-trend-dev-20261216.json)).

**12-16 09:59~13:00 운영 증분 배포 완료 (`98e21b8d → 58a63d47 → fdce61c5`, Flyway V102·V103, compose `56283f2b…896a` 유지):**
- **건전성 시퀀스 갭 거짓 양성 해소 (`fdce61c5`):** `V8` `paper_trading."order"`가 `public.order_id_seq`를 공유해 모의투자 거래 시 발생하던 거짓 양성(실제 롤백 0건)을 `OrderRepository.findOrderSequenceGap()`의 `GREATEST(MAX(public."order".id), MAX(paper_trading."order".id))` 보정으로 해소.
- **FD10 1차 관측성:** 비침습 스케줄러 실행 시간·지연·오류·실시간 보호·풀 관측성(`/api/v1/observability/runtime` + Prometheus + Grafana 23패널, 매매 엔진 0변경) 운영 반영.
- **FD13 1차 체결 드리프트·원천 기록 (`6743804c`):** `V102`(`NUMERIC(20,8)`·`order_id` 멱등), `afterCommit + REQUIRES_NEW` 격리, `DYN_PAPER` 경보 배제, `wasExecuted`/`ema200Pass` 수정, `LogController`·`PaperTradingController` 기존 DB 열 노출 운영 반영.
- **FD05 1차 건전성·브리핑·워치독:** `V103`(`daily_health_snapshot` `status`/`error_type`/`trigger_source`), 건전성 실패 스냅샷(`REQUIRES_NEW`) + `HEALTH_CHECK_ALERT` 경보, 아침 브리핑 `BRIEFING_DAILY` 이력·재시도·05:00 `taskExecutor` 오프로드·`saveLogIsolated(REQUIRES_NEW)`, DB 근거 `ScheduledJobWatchdogService`(**기본 `app.watchdog.enabled=false`** — 1일 이상 `BRIEFING_DAILY`·`status='OK'` 이력 누적 확인 후 단계 활성화 예정) 운영 반영. N03 스크립트 0변경.
- **FE05 6~10차 + FE06 정리 + FD05 UI 연동 (전체 35화면 완결, FE 156/156 PASS):** 모의투자·설정·로그·전략 관리(목 제거)·관리자 4화면·로그인·백테스트 6화면 라이트/다크 WCAG AA·오류/빈상태 분리·`AccessibleDialog`·`#522..587` 보호·`/admin/health-check` FD05 `FAILED`/출처 표시 연동까지 운영 반영 완료.

**12-16 08:40 운영 증분 배포 완료 (`f149e10a → 98e21b8d`) & FD03·FD06 Stage-C 활성화 완료 (`SHA-256: 56283f2b…896a`):**
- **운영 배포 완료 (`98e21b8d`, 2-SSH 무중단, Flyway V101 유지):**
  - **우선 A 안전 패치 (`1a44e62a`):** `LiveTradingService.detectUntrackedBalances` 결함 3건 해소(LIVE 오픈 0건 조기 반환 제거 + `DYN_PAPER` 포지션·실패 매수 배제, 통합 테스트 7건, Claude **100/100 GO**).
  - **FD06 풀스택 완성 (`f149e10a` + `6bedb1b7`·`4ae61c36`):** 읽기 전용 공유 계좌 ↔ 실자금 세션 자본 대조 API·`/account` 독립 카드 + DB 추적 0건 외부·에어드랍 `EXCLUDED_EXTERNAL` 투명 제외·시장가 `SUBMITTED` 미판정 보강·`UNJUDGED` 시 불일치 경고 병기·`매수평균가 미확인` 안내(BE 10/10 · FE 127/127 GO).
  - **FE05 5차 UI (`8c4e51aa`):** `/admin/health-check`·`/settings/upbit-status` 라이트/다크 WCAG AA·오류/0원/미연결 분리·`EntryPauseNotice`·`PAPER #522..587` 마스킹(FE **131/131 + tsc/build GO**).
  - **운영 스크립트 보강 (`98e21b8d`):** `deploy_incremental_to_prod.ps1` 미결 주문 6종 통일 및 `activate_fd03_fd06_stagec_prod.ps1` 추가.
- **FD03·FD06 Stage-C 운영 활성화 (`activate_fd03_fd06_stagec_prod.ps1` 완료):**
  - 기존 Stage-C compose 영구 백업(`docker-compose.prod.yml.stagec-f4c40a97`, `f4c40a97…826e`) 보존 후 `SESSION_EQUITY_SNAPSHOT_ENABLED="true"`·`ACCOUNT_RECONCILIATION_IGNORED_CURRENCIES="APENFT"` 2줄 삽입(`+2/-0`), `backend` 단독 재기동(`-t 90`), `/actuator/health` `UP`, **`PAPER #522..587` 스냅숏 행 `0` 검증 완료**.
  - 새 Stage-C compose SHA `56283f2b32fb13401ebd9b620057802888870d0fac66c3cbe2e4effc7ab9896a`를 `deploy_incremental_to_prod.ps1` 기본값에 동기화 완료.
  - 브라우저 `/account`에서 `APENFT` `외부·에어드랍 제외` 및 종합 `정상 일치(MATCH)` 육안 확인 완료(12-16 08:43 KST).
- **직전 운영 배포 요약 (`12-15`, `e12f0879`·`451c5ccf`·`f149e10a`):** FD01(`V99`)·FD02(`V101`)·FD03(`V100`)·FD04(`LIVE/DYN_EMERGENCY`·15분 쿨다운·`BACKEND_PID1=java`)·FD06 1·2차·FD15·FE05 1~4차 무중단 반영 완료. 알파 연구 Next Alpha #1(펀딩·베이시스, Net PF `1.01`)·#2(KRW-BTC 할인 회복, 2건/30건 미달) 모두 홀드아웃 미개방·튜닝 없이 드롭 확정([#1](evidence/funding-basis-dev-20261215.json) · [#2](evidence/krw-btc-discount-dev-20261215.json)).
- **H1 `F1+F2 (3.0%)` 전향 모의투자 A/B 9쌍 (`T0 = 2026-12-15 08:29:00 KST`):** 실험군 ON(`#607..615`) vs 대조군 OFF(`#616..624`), `KRW-BTC/ETH/SOL` × 3전략, `H1 LIVE_ALIGNED` 24h/SL5%. 주간 점검: `.\scripts\ops\report_h1_f1f2_ab_prod.ps1`. 파라미터·코인 중도 변경 금지. [사전 등록서](F1F2_FORWARD_AB_PREREG_20261215.md)
- **H1 `F1+F2 + VolTarget (2.5%)` 전향 모의투자 Arm C 9세션 (`T0_VT = 2026-12-15 12:58:00 KST`):** `#625..633`, `KRW-BTC/ETH/SOL` × 3전략. 12-16 08:06 KST 점검 결과 9/9 `RUNNING`, G8 지연·만료 0건, 초기 진입 0건. 주간 점검: `.\scripts\ops\report_h1_f1f2_vt_armc_prod.ps1`. [부속 사전등록서](F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)

**12-10 15:02 실거래 2세션 재개 완료 (`LIVE #216` + `DYNAMIC #95` `RUNNING`):**
- **신규 `LIVE #216` + `DYNAMIC #95` 가동:** `#203`(`EMERGENCY_STOPPED`, 기록 보존)과 동일 파라미터로 `LIVE #216`(`DAILY_SMA20`/KRW-BTC/H1/20,200원/investRatio 0.995/maxInvestment 20,000/SL 5%) 생성 → 서버 `.env` 백업(`.env.bak-20261210`) 후 `TRIAL_COST_CAP_MEMBERS`에 `LIVE:216` 추가(누적 한도 50,000원 유지) + `SUPERVISION_LEASE_*` 4개 비활성화 → `backend` 1회 재기동(**`2026-12-10 15:02:39 KST`**, `/actuator/health` `UP`) → `LIVE #216` 및 `DYNAMIC #95`(`CMI_V2`/H1/10,000원) 모두 **`RUNNING`** 확인.
- **`DYNAMIC REAL` `EXCHANGE_DOWN` 패치 운영 배포 (`12-10 14:51`):** `LiveTradingService(@Order(10))` · `DynamicTradingService(@Order(20), 비트랜잭션 코디네이터 + closeOpenPositionsInTx + 정리 대기 안전망)` 패치 적용. [설계·리뷰 기록](EXCHANGE_DOWN_DYNAMIC_FIX_DESIGN_20261210.md)
- **인프라 정비 완료 (`12-10 14:17`):** Stage-C `docker-compose.prod.yml` 적용(5개 이미지 digest 고정 + `db`/`backend`/`grafana`/`prometheus` `127.0.0.1` 격리). [단계 C 완료 기록](INFRA_HARDENING_PLAN_20261208.md)

## 현재 접점 (2026-12-21 10:13 KST 운영 배포 `be4701d5` 기준)

| 접점 | 확인된 상태 · 기준 |
|---|---|
| 서버 소스·이미지 | `be4701d5` · Flyway V103 · `ExitRuleFormula.BACKTEST_RULESET_VERSION = 6` · 서버 compose `SHA-256: 0c098dbe…c5c8` (5개 이미지 digest 고정 + FD03·FD06 활성, FD05 워치독 ON, FD05 롤백 백업 `.stagec-56283f2b`) |
| 최신 실제 확인 | 2026-12-21 10:13 KST: HEAD `be4701d5`, UP, #217/#96 RUNNING, 보유·미결·정산대기 0. [근거](evidence/exchange-health-false-positive-20261221/README.md) |
| 실거래 세션 | **LIVE #217** (`DAILY_SMA20`/KRW-BTC/20,200원) **`RUNNING`** · **DYNAMIC #96** (`CMI_V2`/H1/10,000원) **`RUNNING`** · (`#216/#95`·`#203`·`#94` 기록 보존) |
| 전향 모의 A/B/C | **A/B 9쌍 (`#607..615` ON vs `#616..624` OFF)** `T0 = 2026-12-15 08:29:00 KST` ([A/B 사전등록](F1F2_FORWARD_AB_PREREG_20261215.md)) · **Arm C (`#625..633`, `F1+F2 + VT 2.5%` 9세션)** `T0_VT = 2026-12-15 12:58:00 KST`, `RUNNING` ([Arm C 사전등록](F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)) |
| 안전 한도·감시 | `TRIAL_COST_CAP_MEMBERS=LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95,LIVE:216,LIVE:217,DYNAMIC:96` (누적 50,000원 유지) · `SUPERVISION_LEASE` 비활성화(`.env.bak-20261210` 백업) · `EXCHANGE_DOWN` 시 무노출 세션 신규 진입 보류, 노출 세션 비상 정지·청산 · FD01 신규 진입 일시중지/월 한도(기본 0 비활성) 가드 탑재 |
| 기존 66세션 (`522~587`) | 63 RUNNING / 3 STOPPED(`576~578` BLAST). **중간 성과 비열람 유지** (FD03 수집 제외·API 403·FE 마스킹 적용) |
| 인프라·노출 | `db(5432)`/`backend(8080)`/`grafana(3001)`/`prometheus(9091)` 전부 `127.0.0.1` 축소 완료 (`frontend :3000`만 외부 개방). SSH 터널로 접속 |
| 종합 검토 기록 | [PROJECT_REVIEW_20261208.md](PROJECT_REVIEW_20261208.md) (검토 기록이며 운영 승인·작업 규칙 변경 아님) |
| Alpha #6 | `#634..637`, `H4_TREND_EXPANSION`, `T0=2026-12-16 22:52:33 KST`, H4 900봉 4/4 PASS |

## 계속 남기는 한계

- 현재 한계·제품 보완은 [현재 계획](LIMITED_LIVE_TEST_PLAN.md)의 미완료 목록을 따른다. 개발 완료 주장과 총괄 수용을 구분한다.
- 휴대폰 실제 수신, 옛 컨테이너 약 12:42~13:48 로그, 11-09 장애/관측 공백 원인은 해소로 바꾸지 않는다.
- 기존 66세션의 중간 성과 비열람과 T0·판정 기준을 유지한다. T0는 위 접점 및 각 사전등록서를 따른다.
- 세션587 중간 성과 출력은 비열람 편차다. 판단에 쓰지 않으며 후속 요청·출력에서 522~587을 제외한다.
- 세션 안 대기만으로 다음 회차 자동 실행을 보장하지 않는다. 미관측 구간을 감시로 기록하지 않는다.

## 이전 인계 찾기

- **2026-11-23~12-07 누적 인계 원문:** [CURRENT_HANDOFF_ARCHIVE_20261208.md](CURRENT_HANDOFF_ARCHIVE_20261208.md)
- **이전 날짜 인계·이력:** [11-12 아침 인계](OVERNIGHT_20261111_HANDOFF.md) 등 날짜가 붙은 파일은 당시 기록이다. 지난 실행 실패·정정·근거는 각 `evidence/` 폴더와 [PROGRESS 보존본](PROGRESS_ARCHIVE_20261112.md)에 남아 있다.

이 문서를 갱신할 때는 실제 마지막 읽기와 제출/수용 근거만 바꾸며 긴 판정 전문을 앞에 쌓지 않는다.
