# 외부 감시기 ↔ Java 내부 가드 대응 감사 (2026-12-08)

4순위 작업 "외부 감시기 단계적 축소"를 위한 준비 문서다. 로컬 저장소만 읽었다. 운영 서버 접속, 배포, 코드 수정은 하지 않았다. 판정은 아래 두 출처의 코드를 읽고 내린 것이다. 운영 서버에서 실제로 시험한 결과가 아니다.

## 0. 대조 기준

| 쪽 | 기준 | 비고 |
|---|---|---|
| 감시기 | `docs/evidence/evaluation-deploy-20261207/monitor95-r2/` (12-07 운영 실행본, 정책 핀 `baf287c6…`) | `pair_monitor.py`(판정·정지 원본), `cont_monitor.py`(연속 운용 반복), `lease_keeper.py`·`lease_api.py`(임대 갱신), `cont_runner.py`·`handover.py`·`transition.py`(시작·인수·인계), `pair_ledger.py`(한도 계산) |
| Java | 운영 배포 커밋 **`581994e6`** (`DEPLOYED.md`) | 현재 작업 가지(main 계열)에는 `SupervisionLease`·`TrialCostCap`·`SessionExecutionGuard`가 **없다**. 아래 줄 번호는 모두 `git show 581994e6:<경로>` 기준이다. |

- 요청에 있던 `docs/PROJECT_REVIEW_20261208.md`는 이 작업 사본에 없어 읽지 않았다.
- `scan12`·`adopt`는 이번 운영본(`start` 전용 진입점)의 보호 판정 경로가 아니어서 제외했다. `adopt` 실행 확인은 §1 표의 B-4에서 다룬다.
- Java 경로는 `web-api/src/main/java/com/cryptoautotrader/api/`를 줄여 `api/`로 적는다.

## 1. 먼저 알아야 할 구조 차이 3가지

1. **대응 방식이 다르다.** 감시기는 이상을 보면 #95를 **정지**한다. 정지 API는 보유를 시장가로 청산한다. 보류(HOLD)일 때는 정지 없이 임대 갱신을 멈춘다. Java 가드는 거의 모두 **신규 매수만 거절**하고, 매도·보호 청산·정지는 막지 않는다(`SupervisionLease` 주석 28–31행, `TrialCostCap` 50–55행). 그래서 "대체 가능"은 *새 돈이 나가는 것을 막는 효과가 같다*는 뜻이다. 열린 보유를 즉시 정리하는 효과까지 같다는 뜻이 아니다.
2. **Java 임대는 외부 감시기를 전제로 설계됐다.** 임대가 켜져 있으면 회원 세션은 살아 있는 임대 없이는 매수하지 못한다(`api/service/SupervisionLease.java:244` `check`). 이 임대를 갱신하는 주체가 `lease_keeper.py`다. 주석은 "감시기의 핀·heartbeat·장부/계좌 일치는 감시기가 확인한 뒤에만 부른다(제품은 그것을 대신하지 않는다)"라고 쓴다(57–58행). 따라서 감시기를 없애려면 임대 설정을 끄거나, 갱신 주체를 다른 것으로 바꿔야 한다. 그대로 두고 감시기만 끄면 #95는 무기한 매수 거절 상태가 된다.
3. **재기동하면 공백이 생긴다.** 임대는 메모리에만 있고, 기동마다 새 `productBootId`를 받는다(`SupervisionLease.java:132`). backend가 재기동하면 임대가 사라져 회원 매수가 즉시 막힌다. 막히는 방향이라 안전하다. 그러나 다시 열려면 사람이 인수(handover/transition)해야 한다. 이 인수 연쇄가 감시기 코드의 큰 부분(`handover.py` 712줄, `transition.py` 645줄, `cont_runner.py` 706줄)을 차지한다. 12-07에도 "전환 상한을 소비해 새 boot를 기존 경로로 인수할 수 없다"는 이유로 배포 반영이 한 번 멈췄다(`evaluation-deploy-20261207/README.md`).

## 2. 1:1 대응표

판정: **완전** = 완전 대체 가능, **부분** = 부분 대체(빈틈 있음), **없음** = 내부 없음, **해당 없음** = 감시기 자신을 위한 판정이라 감시기를 줄이면 함께 사라짐.
우선순위: **A** 바로 덜어낼 수 있음 · **B** 조건을 정한 뒤 축소 · **C** 유지 필수(내부 구현 전까지).

### A. 돈·주문 계약

| # | 감시기 기능 / 정지 조건 (출처) | Java 대응 (파일:줄) | 판정 | 확인된 반례·빈틈 | 우선 |
|---|---|---|---|---|---|
| A-1 | `COST_LIMIT_VIOLATION` — #95 매수 요청액 > 5,500 (`pair_monitor.py` decide) | `DynamicTradingService.java:1810` 매회 상한으로 감액. `DynamicEntryLimits.java:51` 생성 시 상한 ≥5,000 강제. `CapitalReservationService` 포지션당 최종 보호선 | 완전 | 최소 주문 보정(1820행 부근)은 5,000으로 올릴 뿐이고 상한은 5,000 이상이라 넘지 않는다. 직접 DB 수정은 `invalidReason`(`DynamicEntryLimits.java:130`)이 매수를 막는다. | A |
| A-2 | `EXCLUDED_COIN_VIOLATION` — BTC·ETH 매수 | `DynamicEntryLimits.java:133` `entryBlockReason`, `:140` `filter`. 호출 `DynamicTradingService.java:991`, `:2338` | 완전 | 없음 | A |
| A-3 | `CAP_NO_FURTHER_ENTRY` — 누적 한도 부족 + 무보유이면 정상 종료 | `TrialCostCap.java:226` `check`. `CapitalReservationService.java:228` ①-4 | 완전 | 감시기는 이 경우 "정상 종료(정지)"로 처리하고, Java는 매수만 거절한 채 세션을 RUNNING으로 둔다. 차이는 세션을 닫느냐뿐이다. | A |
| A-4 | `SESSION_BUDGET_EXHAUSTED` — #95 감시 구간 예산 11,027.5원 초과 예상 | 없음. `TrialCostCap`은 4개 회원의 **합계** 50,000원만 본다. | 없음 | 세션별 예산은 감시기만 지킨다. 합계 한도가 최종 상한이라 큰 사고는 아니지만, 감시기를 빼면 이 기준이 사라진다. | C |
| A-5 | `LIVE203_RESERVE_PROTECTED` — #95 다음 매수가 #203 첫 매수 몫 20,050원을 잠식 | 없음 | 없음 | 회원 간 몫을 나누는 로직이 Java에 없다. 빼면 #95가 #203 몫을 먼저 쓸 수 있다. | C |
| A-6 | `CONTRACT_MISMATCH` — 세션 설정이 등록값과 정확히 같은지(REAL, 전략, H1, 자본, 비율, 손절 5, 파라미터 등) (`pair_monitor.py` `CONTRACT`) | 일부: `DynamicEntryLimits.invalidReason`(형식 위반 시 매수 거절), `SupervisionLease.fingerprintRule`(273행, 회원 여부만) | 부분 | Java는 "형식이 맞는가"만 보고 "등록한 값과 같은가"는 보지 않는다. 예를 들어 실행 중 `invest_ratio`가 바뀌어도 형식만 맞으면 통과한다. | C |

### B. 주문 상태·정산

| # | 감시기 기능 / 정지 조건 | Java 대응 | 판정 | 확인된 반례·빈틈 | 우선 |
|---|---|---|---|---|---|
| B-1 | `ORDER_UNKNOWN` — 알 수 없는 상태 주문이 1건이라도 있으면 즉시 정지 | `SupervisionLease.java:390` `renewProblem`: 유예(`settle-grace-seconds`, 60~3600초)보다 오래된 미종결 주문이 있으면 갱신을 거절 → 최대 90초 뒤 임대 만료 → 매수 거절 | 부분 | ① 유예 시간 안에서는 UNKNOWN을 허용한다(감시기는 즉시 정지). ② V91 수동 조정 뒤에도 UNKNOWN 상태가 남으므로(`claude-protection-final-20261207` PF1) 갱신이 영구 실패할 수 있다. 막히는 방향이지만, 원인을 알리는 경보가 없다. | B |
| B-2 | `BUY_TERMINAL_UNPROVEN` — FAILED인데 미체결 증거가 없거나, CANCELLED인데 취소 확인이 없는 매수 | 없음. `SupervisionLease`의 `NOT_TERMINAL_ORDER`(368행)는 FAILED·CANCELLED를 **종결**로 본다. | 없음 | 체결됐을 수도 있는 "실패" 매수를 Java는 걸러내지 않는다. 누적 한도에서는 보수적으로 집계되지만, 보유 불일치를 알려 주지는 않는다. | C |
| B-3 | `SETTLEMENT_UNRESOLVED` — 회계 대기·매도 미반영·정리 대기·진행 중 주문이 900초 넘게 남음 | `SupervisionLease.java:390` `renewProblem`(오래된 미종결·정리 대기·오래된 CLOSING) → 갱신 거절 → 매수 거절 | 부분 | 매수 차단 효과는 같다. 다만 ① 정지·알림이 없다. ② **`02d5ef79` 반례**: 같은 세션·코인에 오래된 활성 SELL이 남으면 `OrderExecutionEngine.java:692` "중복 주문 거부"가 새 손절 매도를 막는다. 배포본은 LIVE에만 경고·알림을 붙였고(`LiveTradingService.java:2681` `warnProtectionSellBlocked`, 호출 `:3603`), **DYNAMIC에는 같은 경고가 없고 차단 여부도 검증되지 않았다**(PF1 README 28행). 원인 경로인 CLOSING 타임아웃의 OPEN 롤백은 `LiveTradingService.java:3005`에 있다. 감시기의 정지 API 청산도 같은 차단에 걸릴 수 있으므로, 이 빈틈은 감시기로도 완전히 메워지지 않는다. | C |
| B-4 | 정지·비상정지 직전에 같은 실행인지 확인(`ADOPTED_START_CHANGED`·`…UNCONFIRMED`, 409/503 보류) | `SessionExecutionGuard.java:107` `requireExpectedExecution`(권고 잠금 + `started_at` 비교). `DynamicTradingService.java:709` `stopSession(sid, expected)`, `:716` `emergencyStop` | 완전 | 서버 쪽 원자적 확인이 있다. 다만 이 기능은 **외부 정지 POST를 위해** 존재한다. 외부 정지가 사라지면 이 대응도 필요 없어진다. | A(정지 경로와 함께) |

### C. 외부 활동·계좌

| # | 감시기 기능 / 정지 조건 | Java 대응 | 판정 | 확인된 반례·빈틈 | 우선 |
|---|---|---|---|---|---|
| C-1 | `FOREIGN_SPENDING` — 앱 안의 다른 실자금 세션이 매수 | `TrialCostCap.java:240` `non-members=REJECT` → 비회원 실자금 매수 거절 | 부분 | 회원(LIVE215·DYNAMIC94)은 Java가 허용하지만 감시기는 "외부"로 보고 정지한다. 회원 목록을 #203·#95 둘로 줄이면 완전 대체에 가까워진다. | B |
| C-2 | `FOREIGN_REAL_RUNNING` / `FOREIGN_ACTIVITY` — 다른 REAL 세션이 RUNNING이거나, 다른 세션에 주문·보유·정리 대기가 있음 | 없음. Java는 매수만 막고 실행 자체나 매도는 막지 않는다. | 부분 | 비회원 세션의 매도·정리처럼 "돈이 나가지 않는 활동"은 Java가 감지하지 못한다. 위험도는 낮다. | B |
| C-3 | `RECONCILE_MISMATCH` — 자정(KST)마다 거래소 현금·잔량과 장부 대조, 불일치 시 정지 (`cont_monitor.py` 697행, `pair_ledger.reconcile`) | 없음. `OperationalHealthCheckService.java:113` `checkBalanceConsistency`는 매일 08:30에 **세션 내부 잔고 정합성**만 보고 Discord로 알린다. 거래소 계좌와 대조하지 않는다. | 없음 | 거래소에서 사람이 직접 매매하는 등 **앱 밖 활동**을 잡는 수단이 감시기뿐이다. | C |

### D. 감시 자체·배포 무결성

| # | 감시기 기능 / 정지 조건 | Java 대응 | 판정 | 확인된 반례·빈틈 | 우선 |
|---|---|---|---|---|---|
| D-1 | `PIN_CHANGED` — git HEAD, backend·frontend 이미지·기동 시각·재시작 수 변경 (`cont_monitor.py:132` `read_pins`) | `SupervisionLease.java:132` 기동마다 새 `productBootId` → 재기동하면 임대가 사라져 매수 거절. 갱신 시 검토 핀 대조(282행 이후). | 완전(매수 차단 기준) | 실행 코드가 바뀌려면 재기동해야 하므로 boot 결속으로 충분하다. 디스크의 git HEAD나 frontend만 바뀐 경우는 돈과 무관하다. 대신 재기동 뒤 재개는 사람의 인수가 필요하다(§1-3). | A |
| D-2 | `WATCHDOG_LOST`·`OBSERVATION_STALE`(30초)·`CAP_READ_STALE` — 감시기와 보조 감시의 생존·최신성 | 임대 TTL 최대 90초(`SupervisionLease.java:88`). `lease_keeper`는 보조 감시·DB·한도·핀이 모두 최신일 때만 갱신한다(`cont_monitor.py` 732–736행). | 완전(매수 차단 기준) | 감시기는 이 경우 #95를 **정지·청산**한다. Java로 넘기면 "매수만 막고 보유는 내부 손절·익절에 맡긴다"로 정책이 바뀐다. 이 정책 변경은 사용자가 결정할 일이다. B-3의 DYNAMIC 손절 차단 빈틈이 닫히기 전에는 보유 보호가 완전하지 않다. | B |
| D-3 | `CLOCK_MOVED` — 한 반복의 벽시계 점프 2초 초과 | 임대는 단조 시계(`System.nanoTime`, 36행), 정산 유예는 DB 시계(`SupervisionLease.java:397`) | 해당 없음 | 감시기 자신의 시간 판정을 지키는 장치다. 감시기를 줄이면 함께 사라진다. | A |
| D-4 | `OPERATOR_CANCEL` — CANCEL 표지가 생기면 정지 | 일반 정지 API(`DynamicTradingService` `stopSession`) | 완전 | 사람이 정지 API를 직접 부르면 같다. | A |
| D-5 | `START_NOT_CONFIRMED`·`START_PREDATES_ARMING`·`STOPPED_EXTERNALLY`·`NOT_RUNNING` | — | 해당 없음 | 감시기 수명 관리용 판정이다. | A |
| D-6 | `NO_RECENT_DECISION` 경보 / start 직후 `NO_DECISION_WITHIN_REGISTERED_GRACE` 정지 | 일부: `CandleFreshnessGuard.java:55`(입력 봉이 오래되면 그 회차 진입·청산 생략, 로그·경보) | 부분 | 입력 공백은 Java가 잡는다. 그러나 "봉은 정상인데 판단 행이 안 생김"(스케줄러 정지 등)을 알리는 내부 경보는 없다. | B |
| D-7 | 임대 갱신기 `lease_keeper.py` / `lease_api.py` | `SupervisionLeaseController`(`/api/v1/trading/supervision-lease`, `/renew`) | 해당 없음(짝) | Java 임대가 켜져 있는 한 **반드시 필요하다**(§1-2). 감시기 축소의 마지막 단계에서 임대 설정과 함께 정리한다. | C |
| D-8 | 인수·인계 연쇄 `cont_runner`(start/takeover/adopt), `handover.py`, `transition.py` | 없음. Java는 재기동 뒤 임대를 비운 채 시작할 뿐이다. | 없음 | 보호 기능이라기보다 재기동 공백을 메우는 운영 절차다. 코드가 가장 크고 12-07에도 배포를 막았다. 축소 효과가 가장 크지만, Java 쪽에 "재기동 뒤 안전한 자동 재개" 설계가 먼저 있어야 한다. | B(설계 선행) |

## 3. 정리

| 우선 | 항목 | 해석 |
|---|---|---|
| **A 바로 덜어낼 수 있음** | A-1, A-2, A-3, B-4, D-1, D-3, D-4, D-5 | Java가 같은 매수 차단을 이미 원자적으로 한다. 감시기의 정지 판정에서 빼거나 경보로만 남겨도 새 돈이 더 나가지 않는다. 단, 감시기 코드를 고치면 정책 핀이 바뀌므로 검토·재수용 절차를 거쳐야 한다. |
| **B 조건부** | B-1, C-1, C-2, D-2, D-6, D-8 | "이상 시 정지·청산"을 "매수 차단 + 내부 보호 청산"으로 바꿀지에 대한 **정책 결정**이 먼저다. C-1은 회원 목록을 줄이면 바로 A가 된다. |
| **C 유지 필수** | A-4, A-5, A-6, B-2, B-3, C-3, D-7 | Java에 해당 기능이 없거나 빈틈이 확인됐다. 특히 **C-3 계좌 대조**와 **B-3 DYNAMIC 보호 매도 차단**은 감시기를 빼면 아무것도 지키지 않는 영역이다. |

**축소 전에 닫아야 할 Java 쪽 작업(후보, 이번에 구현하지 않음)**
1. 활성 SELL 판정 범위를 같은 포지션으로 좁히고, DYNAMIC에도 보호 매도 보류 경고를 붙인다(B-3, `OrderExecutionEngine.java:692`).
2. 거래소 계좌와 장부를 대조하는 내부 점검과 경보를 만든다(C-3). 기존 `OperationalHealthCheckService`를 확장하는 방안이 있다.
3. 세션별 예산과 회원 간 몫을 `TrialCostCap`에 넣을지 결정한다(A-4, A-5).
4. 실행 중 세션 설정이 등록값과 같은지 확인하는 기능(A-6)과, 증거 없는 FAILED·CANCELLED 매수의 판정(B-2)을 넣는다.
5. 재기동 뒤 재개 방식을 정한다(D-8). 사람의 인수를 계속 요구할지, 내부 자가 점검 뒤 임대 없이 재개할지 결정해야 한다.

**검증 한계**: 모든 판정은 `581994e6` 소스와 `monitor95-r2` 소스를 읽고 내린 것이다. Java 임대·한도의 실제 운영 설정값(`settle-grace-seconds`, `members`)은 운영 env를 읽지 않아 확인하지 않았다. B-3의 DYNAMIC 차단 여부는 PF1 README에도 "찾지 못한 범위"로 남아 있으므로, 이 문서에서도 미검증으로 둔다.
