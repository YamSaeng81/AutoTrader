# 실거래 재개 유지보수 창 실행 절차 (2026-12-18 작성, 실행 전 단계별 승인 필요)

- **목적:** 12-17 비상정지 개선(시세 장애 시 무노출 세션은 정지 대신 신규 진입 보류) + B2 + B1을 배포하고, 같은 파라미터의 **새 LIVE·DYNAMIC 세션**으로 실거래를 재개한다. FD05 워치독은 compose 예외 승인 시 같은 창에서 활성화한다.
- **배포 대상:** 브랜치 `claude/outage-hold-b1b2-fd05-20261218`(운영 계열 `2c6ec2ce` 후손). 포함: W4 `842ab5c7`(판정 개선+B2), W5 `433e1d0b`(B1), W6 `c6680c48`(FD05 스크립트 보완). Flyway 변경 없음. [판정 개선](../exchange-outage-hold-20261218/README.md) · [B1](../b1-poll-active-orders-20261218/README.md) · [FD05 보완](../fd05-activation-preflight-20261217/README.md) · [12-17 원인](../emergency-stop-20261217/README.md)
- **backend 재기동 횟수:** 2회(①배포, ②`.env` 회원 추가 반영 — FD05 활성화를 승인하면 ②에 묶는다).
- **사용자 승인 3건(각각 따로):** (A) 배포, (B) 새 세션 생성·`.env` 회원 추가·시작, (C) FD05 compose 예외(Stage-C compose `56283f2b…896a`에 1줄 추가 → 새 SHA). C를 승인하지 않으면 ②는 일반 backend 재생성으로 한다.
- **보호 원칙:** 보호 66세션(#522..587) 비열람, N03 무변경. 아래 모든 읽기 스크립트는 보호 세션을 조회하지 않는다.

## 0. 시간 창 (모두 KST)

- 금지: 04:50~05:50(브리핑), 08:20~09:05(건전성 점검), 09:50~10:15·21:50~22:15(N03), 매시 00~05분(H1 마감), Alpha #6 H4 마감 전후(00:50~01:10, 04:50~05:10, 08:50~09:10, 12:50~13:10, 16:50~17:10, 20:50~21:10).
- 권장: **배포 10:20 시작 → FD05/재기동 ② 11:20~11:40**, 또는 배포 14:20 → ② 15:20~15:40. FD05 스크립트는 당일 05:00 브리핑 성공·08:30 SCHEDULED OK 이력이 있어야 통과하므로 09:10 이후에만 가능하다.

## 1. 사전 (로컬, 조율자 담당 — 실행 전 완료 표시)

1. 통합 브랜치 전체 시험 결과 확인(§6 기록). 실패는 기존 날짜 의존 `EntryPriorityRoundsTest` 1건 외 0이어야 한다.
2. 운영 계열 브랜치 `YamSaeng81/project-review-architecture-strategy`(nerite 작업 공간)를 통합 브랜치로 fast-forward. `deploy_incremental_to_prod.ps1`은 기본 `-RepoRoot`가 nerite 작업 공간의 HEAD를 배포한다.
3. 기대값 기록: `git -C ..\nerite rev-parse --short HEAD` = **배포 커밋**(§6에 기록).

## 2. 배포 (승인 A) — 재기동 ①

```powershell
cd C:\Users\SangJoon_Lee\orca\workspaces\crypto-auto-trader\nerite
git log --oneline -1          # 기대: §6의 배포 커밋
.\scripts\ops\verify_prod_health_readonly.ps1
```
- 기대: backend UP, `LIVE #216`·`DYNAMIC #95` `EMERGENCY_STOPPED`, 실자금 열린 포지션·미결 주문 0, compose SHA `56283f2b…896a`. **다르면 멈춤.**

```powershell
.\scripts\ops\deploy_incremental_to_prod.ps1
```
- 기대 순서: `ACTUAL_COMPOSE_SHA=56283f2b…` → `OPEN_POS=0, UNRESOLVED_ORDERS=0` → `UNTRACKED_CONFLICTS=0` → Flyway 최신 `103` → `PREFLIGHT_OK` → `YES` 입력 → 빌드 → `Backend UP` → `NEW_HEAD=<배포 커밋>` → `RESTORED_COMPOSE_SHA=56283f2b…`.
- **멈춤:** `ABORT`/`ERROR`/exit ≠ 0, Flyway가 103이 아님, NEW_HEAD 불일치. 자동 재시도하지 않는다.
- 보고: 출력 전체(특히 PREFLIGHT 블록과 사후 검증 블록).

## 3. 새 세션 생성 (승인 B) — 시작 버튼은 누르지 않는다

웹 화면(`:3000`)에서 생성만 하고 `CREATED` 상태로 둔다.

| 종류 | 파라미터 (#216/#95와 동일) |
|---|---|
| LIVE | `DAILY_SMA20` · `KRW-BTC` · `H1` · 초기자본 20,200원 · investRatio 0.995 · 1회 최대 20,000원 · 손절 5% · maxHoldHours 0 |
| DYNAMIC | `CMI_V2`(COMPOSITE_MOMENTUM_ICHIMOKU_V2) · `H1` · REAL · 10,000원 · 그 밖의 값은 #95 상세 화면과 동일 |

- 보고: 새 ID 2개(`LIVE #<L>`, `DYNAMIC #<D>`), 두 세션 상태가 `CREATED`인지.
- 제한시험 규칙: LIVE `DAILY_SMA20`은 `CREATED`·`started_at` 없음에서만 시작 가능하다(최초 시작 1회). 56일은 새 `started_at`부터 센다.
- 누적 비용 한도: 화면 또는 `GET /api/v1/trading/trial-cost-cap`에서 남은 한도를 확인한다. 남은 한도가 새 두 세션 1회 매수 합(20,000 + 10,000 + 수수료)보다 작으면 **멈추고 보고**(한도 조정은 별도 결정).

## 4. `.env` 회원 추가 (승인 B)

```bash
ssh -p 1822 manicstr@yhpapa.iptime.org
cd ~/crypto_trader/AutoTrader
cp -p .env .env.bak-20261218
grep -n '^TRIAL_COST_CAP_MEMBERS=' .env
```
- 기대(정확히 한 줄): `TRIAL_COST_CAP_MEMBERS=LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95,LIVE:216`. **따옴표가 있거나 값이 다르면 멈추고 원문을 보고**(아래 sed를 쓰지 않는다).

```bash
sed -i 's/^TRIAL_COST_CAP_MEMBERS=LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95,LIVE:216$/TRIAL_COST_CAP_MEMBERS=LIVE:203,LIVE:215,DYNAMIC:94,DYNAMIC:95,LIVE:216,LIVE:<L>,DYNAMIC:<D>/' .env
grep -n '^TRIAL_COST_CAP_MEMBERS=' .env
diff .env.bak-20261218 .env
exit
```
- `<L>`, `<D>`는 §3의 숫자로 바꾼다. 기대: diff가 그 한 줄만 바뀜. 기존 회원은 지우지 않는다(누적 사용액 유지).

## 5. 재기동 ② — 둘 중 하나

**5-C. FD05 활성화를 승인한 경우 (승인 C):** 11:20~11:40 등 권장 창에서.

```powershell
cd C:\Users\SangJoon_Lee\orca\workspaces\crypto-auto-trader\nerite
# 현재 PowerShell 창에서 직접 호출한다. `powershell -File`로 부르면 배열 인자가 쪼개져 SshPort 바인딩 오류가 난다(12-18 실측).
.\scripts\ops\activate_fd05_watchdog_stagec_prod.ps1 -ExpectedHead <배포 커밋 short> -ExpectLiveIds 216,<L> -ExpectLiveStatuses EMERGENCY_STOPPED,CREATED -ExpectDynamicIds 95,<D> -ExpectDynamicStatuses EMERGENCY_STOPPED,CREATED
```
- 기대: 사전 점검 OK(`TRADE_GUARD=0|0|0`, 당일 BRIEF/HEALTH ≥1, WATCHDOG=0, 상태 assert OK) → `YES` → 백업 일치 → `DIFF_AND_INVARIANT_CHECK=OK` → `NEW_STAGE_C_COMPOSE_SHA=<새 값>` → Backend UP → 환경 true → PID1 java → 재기동 뒤 상태 assert OK.
- `.env` 변경도 이 backend 재생성으로 함께 반영된다.
- **멈춤:** 어떤 검사든 실패, 예상 밖 경고. 재기동 뒤 실패면 스크립트가 출력하는 수동 복구 원문을 **바로 실행하지 말고** 보고한다(추가 재기동은 별도 승인).
- 보고: 새 compose SHA(조율자가 `deploy_incremental_to_prod.ps1` 기본값과 문서에 동기화).

**5-N. FD05를 승인하지 않은 경우:**

```bash
ssh -p 1822 manicstr@yhpapa.iptime.org
cd ~/crypto_trader/AutoTrader
sha256sum docker-compose.prod.yml      # 기대: 56283f2b32fb13401ebd9b620057802888870d0fac66c3cbe2e4effc7ab9896a
docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend
for i in $(seq 1 24); do curl -fsS http://127.0.0.1:8080/actuator/health && break; sleep 5; done
docker compose -f docker-compose.prod.yml exec -T backend sh -c 'cat /proc/1/comm'   # 기대: java
exit
```

## 6. 시작과 사후 확인 (승인 B)

1. 웹 화면에서 `LIVE #<L>` 시작 → `DYNAMIC #<D>` 시작. 두 세션 `RUNNING` 확인.
2. `.\scripts\ops\verify_prod_health_readonly.ps1` — UP, 새 두 세션 RUNNING, `#216/#95` EMERGENCY_STOPPED 유지(이 스크립트의 [3]은 12-18부터 `LIVE id >= 216`·`DYNAMIC id >= 95`를 보인다).
3. 남은 한도 화면에서 회원에 `LIVE:<L>`, `DYNAMIC:<D>`가 보이는지 확인.
4. 보고 항목: 각 단계 시각, 배포 커밋, 새 세션 ID와 started_at, compose SHA(전/후), 오류·경고 원문.

## 7. 조율자 기록 (실행 후)

- `CURRENT_HANDOFF.md`·`LIMITED_LIVE_TEST_PLAN.md` §1/§4·`PROGRESS.md` 갱신, FD05 새 SHA 동기화(활성화한 경우), `report_*` 스크립트의 세션 ID 기본값 확인.

## 기록 (조율자 채움)

| 항목 | 값 |
|---|---|
| 통합 브랜치 전체 시험 | `./gradlew :web-api:test --offline --continue` (2026-12-18, `fad3fc46` 기준, 7분 43초): **1,967건 · 실패 1 · 오류 0 · 건너뜀 166**. 실패 1건 `EntryPriorityRoundsTest`(사전 등록 순서 승인)는 변경 전 `6d5dbefe`에서도 W4·W5 작업자가 각각 재현한 날짜 의존 기존 결함(임의 캔들이 현재 시각보다 앞서 승인 만료). 건너뜀은 로컬 PostgreSQL 필요 시험 등 |
| 배포 커밋 | `4a1f090e`(서버 `2c6ec2ce → 4a1f090e`, 12-18 오전, compose 무변경 단계). FD05 실행 스크립트 정정 `8ab7b899`·배포 기본값 갱신은 로컬 스크립트만 변경 |
| 새 세션 | `LIVE #217`(DAILY_SMA20/KRW-BTC/H1/20,200), `DYNAMIC #96`(CMI_V2/H1/10,000/REAL/최대 10종목), `.env` 회원 `LIVE:217,DYNAMIC:96` 추가 |
| FD05 활성화(재기동 ②) | 10:40 KST, diff +1/-0(`SCHEDULED_JOB_WATCHDOG_ENABLED: "true"`), 5 digest·FD03/FD06 보존, `NEW_STAGE_C_COMPOSE_SHA=0c098dbed11fe5a7083a791a3e344358c3a5f7f3af3ebb285811b7019f05c5c8`, 새 영구 백업 `docker-compose.prod.yml.stagec-56283f2b`, Backend UP 7회차, PID1 java, 세션 상태 assert 적용 전/후 OK, 보호 제외 모의 RUNNING 44 |
| 실행 중 실패(서버 무변경) | ① `powershell -File`로 배열 인자 전달 → `SshPort` 바인딩 오류(SSH 전). ② V103 확인의 bash `grep -E '^[0-9]+\z'`(PowerShell 문법) 불일치 → `set -e` 무음 exit 1. `8ab7b899`로 `'^[0-9]+$'` 복원 |
| 시작 후 읽기 전용 점검 | 11:07 KST `verify_prod_health_readonly.ps1`: HEAD `4a1f090e`, compose `0c098dbe…`, UP, `#217`·`#96` RUNNING, 실자금 보유·미결·정산대기 0, 보호 66세션 63 RUNNING/3 STOPPED, 08:30 SCHEDULED OK, `WATCHDOG_ALERT` 0건 |
| 사후 확인 | 11:1x KST 워치독 감지 로그(`[Watchdog].*key=`, 최근 40분) 0건, 시험 비용 한도 잔액 정상(사용자 화면 확인). 남은 것: 12-19 05:00/08:30 주기 뒤 워치독 무경보 |
