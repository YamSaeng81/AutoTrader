# 12-02 야간 Claude 작업 인계 (12-03 08:00 인계용)

작성: Claude, **12-02 17:10 KST 기준** 로컬 작업만. 지시서: [CLAUDE_NIGHT.md](../ui-adopt-rollout-20261202/CLAUDE_NIGHT.md).
서버 읽기·SSH·설정·핀·임대·세션 제어·주문·배포 **0회**. 전체 회귀·jar·프런트 빌드 **0회**. 운영 관측 회수는 Codex 몫이다.
사용률은 이 세션에서 실제로 관측할 수 없었다 — **미확인**(0%나 80% 미만이라고 쓰지 않는다).

| 작업 | 상태 | 핵심 | 근거 |
|---|---|---|---|
| §0 BLEND 입력 경보 코드 경로 | **완료(코드 연결)**. 원인(무체결/수집 실패)은 **미확정** | 감시 목록 → 입력 검사에서 빈 목록 → 그 코인만 그 회차 평가 제외. 신호 기록 없음(HOLD 아님) | 아래 §0 |
| §1 기대 실행 식별자 정지 API | **후보 제출 `ee972e9d`** (기점 43e13c76, 독립 가지). 개발 시험 통과, 수용·배포 아님 | 세션별 권고 잠금을 시작·복구 재시작과 기대값 있는 정지가 공유. 반례로 필요성 확인 | 아래 §1, [execstop/](execstop/) |
| §2 #203·#94 단계 표 / 원인 집계기 | **완료**. 집계기 원본은 구분 못 함 → 별도 사본 r2로 최소 보완, 22/22 | 무임대 RUNNING = 승인 관문 신규 매수 차단, BLEND = 입력 차단, 12-01 강제 청산 ≠ 자연 청산 | 아래 §2, [cause-r2/](cause-r2/) |

---

## §0 BLEND 입력 경보 — 어디서 걸리나 (기점 43e13c76 코드)

대상 로그(16:33:26 KST): `KRW-BLEND:H1 판정 불가 (DYNAMIC) … 결측 3칸(허용 2) — 완료 봉 496개 / 기대 499개 (2026-11-11T12:00Z ~ 2026-12-02T06:00Z)`.

**경로.** 감시/후보 선택은 통과한다. 걸리는 곳은 그 다음의 H1 입력 검사다.
1. `DynamicTradingService.processScanningTick` — 감시 목록(`resolveWatchlist`)에 BLEND가 있다. 루프에서 `fetchCandles`를 호출한다. 이 메서드는 `MarketDataSyncService.fetchWithCache`로 캐시를 읽고 빈 칸만 REST로 받으며, 최근 `CANDLE_LOOKBACK=500`봉을 쓴다.
2. 이어서 `freshCandles` → `CandleFreshnessGuard.filter`를 지난다. `problem()`이 결측을 `기대 − 완료`=3으로 계산한다. 공식 점검 공백 예외는 `ExchangeMaintenanceWindows` 안이고 재수집에서도 없던 칸에만 적용되는데, 이번은 해당하지 않는다. 결과가 허용 2칸을 넘으므로 **빈 목록**을 돌려준다.
3. 빈 목록이라 `candles.size() < minCandles`가 참이 된다. 그래서 `insufficientCandles++` 후 `continue`한다. `strategy.evaluate`·`strategy_log`·차단 사유 기록이 **모두 없다**. 결과적으로 HOLD나 차단 BUY로 세지 않는다. 단, SCANNING 완료 로그의 `캔들부족=` 칸에는 실제 이력 부족과 **같은 칸으로 섞인다**. 로그 카운터만으로는 둘을 구분할 수 없다.
4. 보유 중이었다면 `processMonitoringTick`이 `monitorWithoutCandles`로 간다. 이 경로는 시간 초과와 신선한 실시간가 손절·익절만 계속한다. 현재 보유는 0이다(16:39 읽기). 텔레그램 경보는 보유가 있을 때만 나간다(`alertIfHeld`).

**로그 의미.** ERROR는 (코인:타임프레임)별로 **판정 불가가 시작될 때 프로세스당 한 번**만 남는다. 이후 회차는 DEBUG다. 회복은 WARN `[캔들 최신성] KRW-BLEND:H1 판정 재개`로만 드러난다. 따라서 새 ERROR가 없다는 것은 회복이 아니다. 재기동하면 같은 상태의 ERROR가 다시 찍힌다.

**자동 결측 재수집** (`CandleGapBackfillService.backfillActivePairs`, `@Scheduled fixedDelay=5분, initialDelay=2분`):
- 대상은 최근 1일 안에 봉이 있는 (코인, 타임프레임)이다(`findActivePairs`). 범위는 최근 520칸에서 저장된 첫 봉과 마지막 봉 사이의 빈 칸이다.
- 처음 보는 칸은 묻는다. **6시간보다 오래된 칸은 "거래소에도 없음"으로 기록되면 프로세스당 한 번만 묻고, 재기동 전까지 다시 묻지 않는다.** 최근 6시간 칸은 30분 간격으로 최대 4회 묻는다.
- 결과 로그는 셋이다:
  - 채움: WARN `… 다시 받아 채웠다`
  - 거래소에도 없음: INFO `… 거래소에도 봉이 없다(체결 없음·거래소 점검): <구간>`
  - 수집 실패: WARN `… 수집 실패 — 10분 뒤 다시 시도`
- "거래소에도 없음"은 공식 점검 구간 안일 때만 결측에서 빠진다. 그 밖의 무체결은 계속 결측으로 센다(보호 유지).
- backend는 16:32:11에 재생성됐으므로 16:34경부터 재수집이 돌았을 것이다. 그런데도 16:33:26 경보 이후 결측이 남아 있다면 그 칸은 둘 중 하나다. 재수집 조회 시점에 업비트에도 봉이 없었거나(INFO 로그), 조회가 실패했다(WARN 로그). **어느 쪽인지는 보존 파일로 알 수 없다.**

**회복 시점.** 칸이 거래소에 없다면 채워지지 않는다. 결측이 2칸 이하가 되는 때는 가장 오래된 결측 칸이 500봉 창에서 밀려날 때다. 결측 칸의 위치를 모르므로 시점은 **지금부터 최대 약 20일 사이 미확정**이다(창 시작 11-11T12:00Z).

**다음 최소 읽기 제안(Codex 판단·실행, 모두 읽기 전용):**
1. backend 로그(16:32 기동 이후)에서 `[결측 재수집] KRW-BLEND:H1`을 찾는다. 채움·거래소에도 없음·수집 실패 중 무엇인지와 칸 구간이 바로 나온다.
2. 같은 로그에서 `[캔들 최신성] KRW-BLEND:H1 판정 재개`를 찾는다(OPEN/RECOVERED 구분).
3. 필요할 때만 `SELECT time FROM market_data_cache WHERE coin_pair='KRW-BLEND' AND timeframe='H1' AND time >= '2026-11-11T12:00Z' ORDER BY time`을 읽는다. 결측 칸 위치를 알면 창에서 밀려나는 시각, 즉 자연 회복 시각을 계산할 수 있다.

보호 완화·허용칸 변경·수동 재수집·빈 봉 생성은 제안하지 않는다. 경보가 있다는 이유만으로 작동 중인 보호를 바꾸지 않는다.

---

## §1 기대 실행 식별자에 따른 정지 — 후보 `ee972e9d`

가지 `candidate/expected-execution-stop-43e13c76`(push 완료), 작업 사본 `D:/tmp/execstop-43e13c76`. 제품·운영 배포 SHA에 합치지 않았다. 자동 감시기 API 경로 수정·임대 설정은 하지 않았다.

### 계약

- `POST /api/v1/trading/sessions/{id}/stop`, `…/emergency-stop`(LIVE)와 `POST /api/v1/dynamic-sessions/{id}/stop`, `…/emergency-stop`(DYNAMIC)에 선택 쿼리 파라미터 `expectedStartedAt`(ISO-8601 Instant)을 추가했다.
- **실행 식별자 = `started_at`.** 이 값을 쓰는 곳은 시작 두 경로뿐이다: LIVE `startLocked`(수동 시작과 거래소 복구 재시작이 공용)와 DYNAMIC `startSession`. 정지는 이 값을 바꾸지 않는다. 다른 RUNNING 전이·SQL 갱신은 없다(검색 확인).
- 기대값이 있으면 세션 실행 잠금을 잡고 DB에서 다시 읽는다. **같은 값이고 RUNNING일 때만** 기존 정지 본체를 실행한다. 그 밖이면 **취소·청산·상태 전이 없이 409 `EXECUTION_CHANGED`**를 낸다(메시지에 현재 상태·started_at 포함).
- 비교 단위는 마이크로초(PG `timestamp` 정밀도)다. 서버가 읽어 보여 준 값을 그대로 보내야 하며, 정밀도를 줄인 값은 거절된다(안전 쪽 실패).
- 파라미터가 **없을 때만** 기존 수동 계약이다. 빈 값·형식 오류는 400이고 변경이 없다. 프레임워크 변환이 빈 값을 null(=기대값 없음)로 바꾸지 않도록 문자열로 받아 직접 해석한다.
- `ExecutionChangedException`은 `IllegalStateException` 계열이 아니다. DYNAMIC 컨트롤러가 그 계열을 200+본문 오류로 바꾸기 때문에 별도 계열로 두었고, 공통 처리기가 409로 응답한다.

### 잠금 근거와 기각한 설계

| 후보 | 판정 | 코드 근거 |
|---|---|---|
| 확인 시 세션 행 `FOR UPDATE` | **기각 — 자기 교착** | 정지·비상정지의 상태 전이 `balanceUpdater.apply`는 `REQUIRES_NEW`다. 같은 스레드의 다른 연결로 같은 행을 UPDATE한다. 바깥 정지 트랜잭션이 행을 잡으면 서로를 기다린다. `DynamicTradingService.emergencyStop` 주석에 2026-08-25 같은 형태의 사고(16세션 29시간 무응답)가 있다 |
| 확인 시 계좌 잠금(`account_capital_lock`) | 기각 — 범위 과대 | 정지 본체(취소 요청 등 외부 호출 포함) 동안 모든 세션의 매수 예약(`reserveForBuy`)과 시작 배정을 막는다 |
| 읽기 1회만 추가 | **기각 — 반례 실측** | 아래 run3 |
| **세션별 트랜잭션 수명 권고 잠금** `pg_advisory_xact_lock(class,id)` | **채택** | 잠그는 곳은 셋뿐이다: 시작·복구 재시작(트랜잭션 맨 앞, 계좌·세션 잠금보다 먼저), 기대값 있는 정지, 기대값 있는 비상정지. 정지 본체 안쪽의 REQUIRES_NEW·체결 반영·평가 루프는 이 잠금을 잡지 않아 자기 교착이 없다. 시작은 기다리는 동안 다른 잠금을 쥐지 않아 순환이 없다. H2 시험 기반은 같은 수명의 JVM 잠금이다(`lockSellSubmission`과 같은 방식) |

외부 호출과 잠금의 관계:
- 시작은 계좌 동기화(`syncBalance`, 외부 호출) 동안에도 이 잠금을 쥔다. 막히는 것은 **같은 세션의 기대값 있는 정지뿐**이다.
- 기대값 있는 정지는 본체(취소 요청 포함) 동안 쥔다. 막히는 것은 같은 세션의 시작·재시작뿐이다. 이때 상태가 RUNNING이면 시작은 어차피 거절된다.
- 계좌·세션 행 잠금 범위는 바꾸지 않았다.

### 시험 (로컬 합성 + 격리 PG 컨테이너 `exstop-pg-20261203`, 127.0.0.1:15441, 새 DB ex_a/ex_b/dg_b/ex_c. 현재 정지 상태)

| 회차 | 내용 | 결과 |
|---|---|---|
| run1 | H2 계약 `ExpectedExecutionStopTest` — 같은 실행 정지, 다른 실행 409 변경0·거래소 호출0, 끝난 실행 409, 잘못된 값(형식·시간대 없음·숫자·빈 값) 400 변경0, 기대값 없는 기존 동작 | 5/5 ([run1](execstop/run1-h2-nolockstart.txt)) |
| run2 | PG 경합 `ExpectedExecutionStopPgTest`, **시작 잠금 없는 중간본** | **6/7 실패(의도한 빨간 단계)**: 시작이 대기하지 않음·시작 쪽 멈춤 지점 없음 ([run2](execstop/run2-pg-nolockstart.txt)) |
| run3 | **반례**(임시 시험, 후보 미포함): 같은 중간본에서 대기 단언을 빼고 끝까지 진행 | 자동 정지(기대 E1=06:00Z)가 확인을 통과한 뒤 사람이 정지·시작해 새 실행 E2(16:56)가 생겼다. 자동 정지·비상정지가 **E2를 STOPPED/EMERGENCY_STOPPED로 만들었다**(LIVE·DYNAMIC 모두). [XML](execstop/TEST-com.cryptoautotrader.api.service.ExpectedExecutionStopCounterexamplePgTest.xml), [원문](execstop/ExpectedExecutionStopCounterexamplePgTest.java.txt). 첫 시도는 치환 오류(`$1`)로 컴파일 실패해 같은 경로로 재실행했고 첫 로그는 덮였다 |
| run4 | 시작·복구 재시작 잠금 추가 후 PG 7/7 + 기존 `DeleteGuardPgTest` 8/8(시작/삭제 경합 포함) + H2 5/5 | 통과. 시작은 PG `wait_event=advisory`로 대기하고, 자동 정지가 끝난 뒤 E2 RUNNING이 유지된다 ([run4](execstop/run4-pg-withlock.txt)) |
| run5 | 시작/정지 경로를 쓰는 기존 H2 시험 19개 클래스(197건) — 전체 회귀 아님 | 197/197 ([run5](execstop/run5-h2-adjacent.txt)) |
| run6 | run5가 앞 결과 XML을 덮어써서 **커밋 SHA `ee972e9d`에 묶인 원본**을 남기려고 대상 두 클래스만 새 DB(ex_c)에서 1회 | PG 7/7, H2 5/5 ([PG XML](execstop/TEST-com.cryptoautotrader.api.service.ExpectedExecutionStopPgTest.xml), [H2 XML](execstop/TEST-com.cryptoautotrader.api.service.ExpectedExecutionStopTest.xml)) |

PG 경합 7건은 다음과 같다:
- ① LIVE stop / DYNAMIC stop / LIVE·DYNAMIC emergency: 확인 직후 사람이 정지하고 다시 시작하는 경우
- ② LIVE 시작 / LIVE 거래소 복구 재시작 / DYNAMIC 시작이 잠금을 쥔 동안 들어온 자동 정지·비상정지: 대기한 뒤 409, E2 불변
- ③ 1µs 차이 → 409 변경0, 같은 값 → 정지, 끝난 뒤 권고 잠금 잔존 0

변경 파일은 [diff-stat](execstop/diff-stat.txt)과 [전체 diff](execstop/candidate-ee972e9d.diff)에 있다. 제품 5개 수정(+113/−9), 새 파일 3개, 시험 2개다.

---

## §2 #203·#94 — 관측/판단/승인/외부 제출/체결/정산 분리 (저장 근거만)

마지막 실제 전체 읽기는 **12-02 16:39:28 KST**([current-073928421821Z.json](../ui-adopt-rollout-20261202/current-073928421821Z.json))다. 16:42 읽기 파일은 0바이트(실패)다. 그 뒤를 관측한 것으로 쓰지 않는다. 새 서버 행·금액 조회는 없다.

| 단계 | #94 12-01 실행 (10:33 시작 ~ 16:34:50 COMPLETE) | #94 12-02 실행 (12:42:47 사용자 시작) | #203 LIVE (DAILY_SMA20 제한시험) |
|---|---|---|---|
| 관측 | 감시기 final COMPLETE/gate PASS, 16:53 회수 | 시점 관측만 있다: 12:46 확인, 16:33 BLEND 경보, 16:39:28. 사이 구간은 연속 관측 아님 | RUNNING 시점: 12-01 10:31·16:53·17:05, 12-02 16:39:28 |
| 판단 | BUY 3 / SELL 0 / HOLD 22 | **미수집**(strategy_log 원천 없음). BLEND H1은 입력 차단으로 평가 제외(§0). HOLD로 세지 않는다 | **미수집**(일봉 마감 판단 원천 없음) |
| 승인 | 실행 1, 정상 보호 차단 2(BLACK_SWAN_GUARD), 기타 0 | **승인 관문에 따른 신규 매수 차단**: 임대 대상 DYNAMIC:94 `valid=false`, 임대 갱신 0. BUY가 나면 예약 단계에서 `SUPERVISION_LEASE_ABSENT`로 거절된다. **전략 무신호·수익성 실패로 분류하지 않는다** | 감시 임대 대상 아님(임대 대상은 DYNAMIC:94뿐). 누적 한도 회원 |
| 외부 제출 | 2건(SOL 매수 1, 관측 기한 강제 청산 매도 1) | 이 실행의 신규 주문 0(12:46 "신규주문0", 16:39 세션 수명 주문 2 = 12-01 실행분, 이 실행에 넣지 않음) | 0(세션 수명) |
| 체결 | 2/2, 미정산 0, 불명 0 | 해당 없음. 보유·미결·반영대기·정리 0(16:39) | 해당 없음 |
| 정산 | 잔량 0. 저장 실현손익 −60.96595208원, 비용 포함 현금 변화 −63.71595169원(대조 차이 0). 두 값은 합치지 않는다 | 해당 없음 | 해당 없음. 현금 변화를 0으로 쓰지 않는다(측정 안 함) |
| 청산 분류 | **운영 강제 1(OBSERVATION_DEADLINE), 자연 0** — 전략 성적으로 집계하지 않는다 | — | — |

**한도는 서로 다른 값이다**(합치거나 대신 쓰지 않는다):
- **누적 매수 한도 50,000원**: 시험 `live-dynamic-20261129`, 회원 LIVE203·LIVE215·DYNAMIC94. 16:39:28 기준 확정 15,456.93132836원, 보수 상한 15,467.93210375원, 잔여 34,532.06789625원, 미확정 0.
- **12월 손실 한도 40,000원**: 11-23 사용자 확정, [12월 계획](../../DECEMBER_SMALL_LIVE_PLAN.md) 표. 달력월 자동 차단이 구현됐다는 뜻이 아니다. 달력월 손익은 월초 경계 원천이 없어 미확정이다.

### 원인 집계기 — 직접 반례와 최소 보완 (원본 미변경)

원본은 [cause-summary-20261201/cause_summary.py](../cause-summary-20261201/cause_summary.py)(SHA256 `11f4dd6d…`)이고 변경하지 않았다. 반례: [runs/counterexample-original.txt](cause-r2/runs/counterexample-original.txt)

1. 제품 문자열 `공유 풀 예약 거절(SUPERVISION_LEASE_ABSENT): …`(DYNAMIC `executeBuy` 반환 → `strategy_log.blocked_reason`, 감시기 SQL `left(…,80)`)이 **기타 차단(결함 검토 대상)**으로 분류됐다. 같은 이유로 예약 단계의 `공유 풀 예약 거절(TRIAL_COST_CAP)`도 정상 보호가 아니라 기타였다. 접두어로만 판정했기 때문이다.
2. 현재 #94 실행(감시 final 없음)을 기존 DYNAMIC 어댑터에 넣으면 전부 미수집이 된다. 무임대 관문을 나타낼 칸이 없다.

보완은 [cause-r2/](cause-r2/)의 별도 사본에서 했다. 결과 SHA256은 `63baf9b4…`이고 [SHA256SUMS](SHA256SUMS)에 있다.
- `block_class`: 예약 거절 문자열의 괄호 안 코드로 판정하고, `SUPERVISION_LEASE_*`는 새 칸 **approval_gate**로 보낸다. 모르는 코드는 기타 그대로 둔다. 상위 5개 잘림 규칙은 유지한다.
- `dynamic_points` 어댑터: 시점 관측에서 RUNNING이면서 해당 대상 임대가 `valid=false`이면 `APPROVAL_GATE_NO_LEASE`로 표시한다. 임대 원천이 없거나 다른 대상이면 미수집, 시점마다 다르면 미확정이다. 판단·주문은 미수집으로 두고, 세션 수명 주문 수는 이 실행에 넣지 않는다.
- `candle_guard_blocks`: 판정 불가 로그를 `INPUT_BLOCK_COIN_EXCLUDED`로 분류한다(원인 미확정, 로그 시점 OPEN까지만).
- LIVE `current_status` pick: 임대 대상이 아니면 "해당 없음(감시 임대 대상 아님)"으로 표시한다.

결과:
- 시험 [test-r1](cause-r2/runs/test-r1.txt) **22/22(첫 회차)**: 기존 13 + 새 합성 8 + 12-02 실제 보존 원천 1. 12-01 실제 원천 대조값은 불변이다.
- 보완본 반례 [counterexample-r2](cause-r2/runs/counterexample-r2.txt): approval_gate 2, normal_protective 1.
- 요약 [summary-20261202.md](cause-r2/summary-20261202.md)
- 실패 회차: 반례 첫 실행 2회가 실패했다. `-I`로 모듈을 못 찾았고, 명령줄 인코딩(cp949) 때문에 출력이 깨졌다. 같은 파일에 덮였고 스크립트 파일([counterexample.py](cause-r2/counterexample.py))로 바꿔 기록했다. 성공 수에 넣지 않았다.

---

## 남은 결정 (사용자/Codex)

1. **§1 후보 검토·수용 여부.** 수용하더라도 자동 감시기가 `expectedStartedAt`을 보내도록 바꾸는 일과 배포는 별도 작업이다(이번 범위 밖, 미착수).
2. 기대값이 있고 started_at은 같지만 이미 RUNNING이 아닌 경우를 **409 EXECUTION_CHANGED**로 묶었다. 별도 코드가 필요하면 결정해야 한다.
3. ① 경합에서 확인 뒤 사람의 기대값 없는 정지가 끼어들면, 자동 **비상정지**는 같은 실행 E1에 그대로 적용된다(STOPPED → EMERGENCY_STOPPED, 새 실행 E2는 영향 없음). 본체 직전에 RUNNING을 재확인해 거절할지 결정해야 한다. 일반 정지는 기존 RUNNING 검사로 거절된다.
4. 시작이 계좌 동기화(외부 호출) 동안 실행 잠금을 쥐는 것을 허용할지(막는 대상은 같은 세션의 기대값 있는 정지뿐).
5. 집계기 r2를 다음 원인 요약에 채택할지. 원본 경로는 그대로다.
6. BLEND 최소 읽기 3개(§0) 실행 여부와 시점.

## 보존

- 제품 후보: `ee972e9d4d734e25bcf314e3ca21671fe6dac0c1`(가지만, 근거와 분리).
- 근거: 이 폴더. 체크섬은 [SHA256SUMS](SHA256SUMS).
- 로컬 격리 PG 컨테이너 `exstop-pg-20261203`은 정지만 했다(삭제하지 않음). 운영·기존 컨테이너는 건드리지 않았다.
