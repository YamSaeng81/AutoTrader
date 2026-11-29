# 등록 시험 누적 매수 원가 한도 — 예약 잠금 안 판정 후보 (Claude, 운영0)

[Codex 검토 지시](../review-monitor-2dc83e33-20261129/README.md)의 ‘Claude 후속 지시’를 따른다. 기존 원본 19개 파일(`live-dynamic-monitor-20261129`), 총괄 사본(`live-monitor-reviewed-20261129`), 운영 중인 LIVE#215는 건드리지 않았다. 운영 접근·배포·세션 시작·설정 변경은 하지 않았다.

| 항목 | 값 |
|---|---|
| 기점 | `1b719645ef907cb1aa45ffa01438fcfda7566758` (현재 운영 제품) |
| 후보 가지 | `candidate/trial-cost-cap-1b719645` = `7afb5df5`. 작업 사본은 `D:/tmp/trialcap-1b719645`. 두 커밋: `1729d01c` 제품·시험, `7afb5df5` 운영 compose 환경 전달만 |
| 원문 | [candidate-1b719645..7afb5df5.patch](candidate-1b719645..7afb5df5.patch) (2커밋. 1b719645에 `git -c core.autocrlf=false am --keep-cr`로 적용하면 트리 `5e6dba3d…`가 가지와 일치함을 확인했다. 같은 저장소의 가지를 직접 써도 된다) |
| 제품 변경 | `CapitalReservationService` +15줄(①-4 호출), 새 `TrialCostCap`·`TrialCostLedger`, `docker-compose.prod.yml` +9줄(`TRADING_TRIALCOSTCAP_*` 전달, 빈 값=비활성). 스키마·세션 파라미터·지문·위험 설정 변경 없음 |
| 커밋 블롭 | `CapitalReservationService` 743bde50…, `TrialCostCap` 36fca348…, `TrialCostLedger` f7a0224c… |

## 1. 제품 원문에서 먼저 확인한 것 (1b719645)

- **모든 앱 실자금 매수는 한 진입점을 지난다.** LIVE `executeSessionBuy`와 DYNAMIC `executeBuy` 실자금 분기 → `OrderExecutionEngine.reserveAndPrepareIntent` → `CapitalReservationService.reserveForBuy`. 그 밖의 `OrderRequest` 생성 지점(Live 1755/1821/2137, Dynamic 2091/2635/2826, PositionService 93)은 모두 SELL이다. 컨트롤러에는 매수 주문 생성 경로가 없다.
- **잠금과 커밋 순서.** `reserveForBuy`는 `account_capital_lock` 행을 `FOR UPDATE`로 잡는다. 같은 트랜잭션에서 한도 확인 → 세션 차감 → 슬롯 → 의도 행(INTENT_READY)을 저장하고 커밋한다. 제출은 커밋 뒤에 한다. 따라서 다음 예약은 잠금을 얻은 뒤 앞 예약의 의도 행을 본다(READ COMMITTED 문장 단위 스냅숏, PG 실측).
- **비용 원천.** `order` BUY 행의 `quantity`(시장가는 KRW 약정액), `reserved_krw`, `applied_executed_funds`·`applied_paid_fee`, `fill_accounting_pending`, `failure_code`, `reported_executed_volume`, `cancel_confirmed_at`.
- **정정 가능성.** 정산 서비스는 `settlement_final`을 세우지 않는다(OrderSettlementService 223). 반영값은 이후 정정될 수 있으므로 확정값만 믿고 한도를 돌려주면 안 된다.
- **수동 조정.** 장기 UNKNOWN 수동 조정은 상태를 UNKNOWN으로 남긴다. 세션 삭제는 soft-delete라 주문 행이 보존된다.

## 2. 후보 계약

```
누적 상한 = prior-krw + Σ(회원 세션의 모든 BUY 행의 행 상한)
승인     ⇔ 누적 상한 + 새 매수액 × (1 + fee-rate) ≤ cap-krw
행 상한  = 0                                   (무체결 입증 행만)
         = max(약정액 × (1 + fee-rate), 반영 체결대금 + 반영 수수료)   (그 밖 전부)
```

- **위치:** `reserveForBuy` ①-4. 계좌 잠금 뒤, 만료(N15)와 LIVE 1회 제한(①-3) 다음, 등록 풀·손실·계좌 여력·차감·의도보다 먼저다. LIVE와 DYNAMIC이 같은 판정을 쓴다.
- **매도대금으로 복원하지 않는다.** 매도 행은 읽지 않는다.
- **무체결 입증으로 0이 되는 경우는 두 가지뿐이다.**
  - `FAILED`이고 근거 코드가 철회 3종·`RISK_REJECTED`·`CLIENT_UNAVAILABLE`·`EXCHANGE_REJECTED` 중 하나이며, 회계 대기 아님, 보고 체결량 0 또는 NULL, 반영값 없음.
  - `CANCELLED`이고 취소 확인이 있으며, 보고 체결량이 **명시적으로 0**, 회계 대기 아님, 반영값 없음.
- **미확정은 상한으로 센다.** 진행 중·UNKNOWN·회계 대기·근거 없는 FAILED·체결량 NULL인 취소·부분 체결 후 취소·모르는 상태가 모두 상한이다. 확인되지 않은 금액을 0으로 채우지 않는다.
- **FILLED도 상한으로 센다.** 정정에 대비하기 위해서다. 보고용 확정 원가는 로그에 따로 남긴다. 시장가 5,500원 1건이면 상한 5,513.75원, 실제 약 5,502.75원으로 1건당 약 11원을 더 보수적으로 센다.
- **판단할 수 없는 행은 거절한다.** 수량이 없거나 0 이하, 음수 금액, 지정가인데 가격이 없는 행이면 `TRIAL_COST_CAP_ROW_INVALID`를 내고 새 예약을 만들지 않는다.
- **조회가 실패하면 예외를 그대로 올린다.** 트랜잭션이 롤백되어 예약·의도·차감이 생기지 않는다.

### 설정 (`trading.trial-cost-cap.*`, 기동 시 1회 해석)

| 키 | 규칙 |
|---|---|
| `trial-id` | `[A-Za-z0-9._-]{1,64}`, 기록용 |
| `cap-krw` | 양수 |
| `prior-krw` | 0 이상이고 `cap-krw` 미만. 앱 DB 밖 원가 |
| `epoch` | ISO-8601 오프셋 포함. 회원 세션은 이 시각 이후에 생성된 것이어야 한다 |
| `fee-rate` | 0.0005 이상 0.05 이하 |
| `members` | `LIVE:<id>,DYNAMIC:<id>,…` 하나 이상, 중복 금지. 제품 코드에 운영 ID가 없다 |
| `non-members` | `ALLOW` 또는 `REJECT`. 기본값 없음 |

- **전부 비어 있으면** 비활성이고 기존 동작 그대로다. 옵션이 없는 기존 세션과 지문은 그대로 유지된다(시험 ①이 기점과 후보에서 같다).
- **하나라도 있으면** 전부 필요하다. 누락이나 형식 오류가 있으면 모든 실자금 매수를 `TRIAL_COST_CAP_INVALID`로 거절한다. 기동은 막지 않으므로 정지·청산·매도는 계속 동작한다.
- **회원 검사:** 회원이 없거나, REAL이 아니거나, `epoch` 이전에 생성됐으면 `TRIAL_COST_CAP_MEMBER_INVALID`로 모든 실자금 매수를 거절한다.
- **회원 밖 세션:** `REJECT`면 `TRIAL_COST_CAP_NON_MEMBER`로 거절한다. `ALLOW`면 이 판정을 지나지 않으므로 그 세션의 지출은 누적에 들어가지 않는다(아래 우회 경로).
- **설정 변경:** 재기동해야 반영된다. 판정에 쓰는 누적은 메모리가 아니라 매 예약 때 DB에서 다시 계산하므로, 재기동 전후 결과가 같다(시험 ②의 재설정 대역).
- **기동 로그로 상태를 확인한다.**
  - 정상: `시험 누적 매수 원가 한도: trial=… cap=… …`
  - 비활성: `… 비활성 (… 미설정 — 기존 동작)`
  - 무효: `🔴 … 설정이 무효다 — 모든 실자금 매수 예약을 거절한다`

## 3. 경계별 증명과 검증

| 경계 | 근거 | 검증 |
|---|---|---|
| 동시 승인 | 같은 계좌 잠금. 의도 행은 잠금을 쥔 트랜잭션에서 커밋된다 | PG ⑤: 서로 다른 회원 LIVE·DYNAMIC이 마지막 여유를 다툼. 둘째가 `account_capital_lock` 대기(`waiting=1`) 뒤 REACHED, 의도 합계 1, 차감 0 |
| 반복 매수·매도 비복원 | 수명 전체 BUY 행 합, 매도 무시 | PG ②: 선행 9,954.18 + 10,025×3 통과, 넷째(50,054.18) 거절. 매도 체결 99,999원이 있어도 거절. 작은 5,000원(합 45,041.68)은 통과 |
| 주문 의도·예약 | 의도 행은 INTENT_READY부터 상한으로 센다. 거절·롤백은 행이 없어 0 | PG ②·⑤: 거절 시 의도·슬롯·차감 0 |
| 부분 체결·취소 | 부분 체결 취소는 상한, 확인된 0체결 취소만 0 | PG ③, 단위 시험 |
| 정정 | `max(약정 상한, 반영값)`이고 FILLED도 상한 | PG ④: 반영값 20,010으로 정정되자 다음 예약 거절 |
| UNKNOWN·회계 대기·근거 없는 FAILED | 상한 | PG ③ |
| 조회 실패 | 예외 → 롤백 | PG ⑥: `order` 표 잠금으로 시간 초과. 실패 프레임이 `service.TrialCostCap.` 안이고 승인·의도·차감 0 |
| 설정 누락·변경·회원 불일치 | 정해진 거절 코드 | PG ⑦ 12항목, 단위 시험 13가지 형식 오류 |
| 재기동 | 메모리 상태가 없다. 매 예약 때 DB 재계산 | PG ② 재설정 뒤 같은 판정 |
| 옵션 없는 기존 동작 | 전부 빈 설정 = 판정 없음 | PG ①: 기점·후보 모두 6회 반복 승인, `strategy_params` 불변. 기존 예약 경로 시험 46/46 |

### 실행 결과 (로컬 격리 PG `timescale/timescaledb:latest-pg15`, 컨테이너 `trialcap-pg`, 운영 접속 0)

| 회차 | 대상 | 결과 |
|---|---|---|
| `cand-r3` | 후보 1729d01c(7afb5df5는 compose만 추가), 새 DB V1~V96 | `TrialCostCapPgTest` 7/7, `TrialCostLedgerTest` 5/5 |
| `base-r3` | 기점 1b719645 + 같은 PG 시험 1파일 | **6/7 실패**(직접 실패 먼저). ②는 50,054원 승인, ④는 정정 뒤에도 승인, ⑤는 두 건 모두 승인(합 50,054), ③·⑦은 한도 판정 없음, ⑥은 실패 위치가 다른 조회. ①만 통과(비활성 불변) |
| `adj-r1` | 후보, 기존 직접 영향 시험 | `CapitalPoolLimitTest` 8, `ConcurrentEntryCapTest` 3, `DynamicEntryLimitsTest` 23, `DynamicPoolReservationTest` 3, `LiveOneEntryLimitPgTest`(PG) 9 — 46/46 |

자세한 내용은 [runs/summary.txt](runs/summary.txt)와 각 XML에 있다.

- 실패 이력: `cand-r1`은 ④에서 시험기의 삭제 순서 문제(외래 키 위반)로 6/7이었다. 고친 뒤 `r2`는 7/7이었다. 그러나 `base-r2`에서 ⑥이 통과해, 단정이 시험 클래스 이름(`TrialCostCapPgTest`)과도 맞는 약한 조건임을 발견했다. 제품 프레임(`service.TrialCostCap.`)으로 강화한 `r3` 결과만 위에 적는다. 제품 코드는 r1~r3 사이에 바뀌지 않았다.
- 시험은 기점에서도 컴파일되도록 후보 기호를 참조하지 않는다. 빈은 이름으로 찾고, 설정은 반사로 주입하며, 코드는 문자열로 비교한다.
- 실행하지 않은 것: 전체 회귀, jar 빌드, 배포, 서버 PG. 지시대로 후보가 수용된 뒤 필요한 범위에서 한다.

## 4. 보장하지 않는 것 (우회·한계)

- **구판 복구·설정 누락:** 1b719645 jar로 되돌리거나 설정을 빠뜨리면 보호가 없다. 앱 밖 감시로 돌아간다. DYNAMIC 시작 전에 운영 jar 해시와 기동 로그의 활성 줄을 반드시 확인한다.
- **앱 밖 주문:** 거래소 웹·API 직접 주문과 다른 프로그램의 주문은 세지 않는다. 이런 원가는 `prior-krw`를 갱신하고 재기동해야 들어간다.
- **회원 밖 `ALLOW`:** 그 세션의 지출은 누적에 없다. 시험 중에는 `REJECT`를 권장한다(SID203 등이 시작돼도 매수가 거절된다).
- **DB 직접 변경:** `order` 행 삭제나 수정(`DbResetService`의 LIVE 주문 삭제 포함), `session_kind`·`session_id` 변경, 회원 세션 행 삭제가 해당한다. 세션 행 삭제는 MEMBER_INVALID로 모두 거절되지만, 주문 행 삭제는 원가가 사라진다.
- **시장가 지출 가정:** 시장가(가격 지정형) 매수의 실제 지출이 `약정액 × (1+fee-rate)`를 넘지 않는다고 가정한다. 이를 넘는 반영값이 보고되면 그 값을 센다. 다만 보고 전 순간까지는 막지 못한다.
- **진입만 막는다:** 이 판정은 새 매수만 막고 세션을 멈추지 않는다. DYNAMIC은 한도에 닿은 뒤에도 신호마다 `ENTRY_REJECTED` 종결 슬롯 1행과 경고 로그를 남긴다. 이는 기존 다른 거절과 같은 경로다. 정지와 잔량 대조는 기존 감시·종료 절차가 맡는다.

## 5. 수용 뒤 운영 반영안 (Codex·사용자 결정, Claude 미실행)

1. 후보 검토가 수용되면 1b719645 + 이 패치로 전체 회귀와 jar 빌드를 하고 해시를 고정한다.
2. 서버 `.env` 설정. 예시이며 값은 결정 대상이다. compose가 이 값을 `TRADING_TRIALCOSTCAP_*`로 넘긴다. 같은 방식인 `TRADING_CAPITALPOOL_*`가 운영에서 이미 동작한다.
   ```
   TRIAL_COST_CAP_TRIAL_ID=live-dynamic-20261129
   TRIAL_COST_CAP_CAP_KRW=50000
   TRIAL_COST_CAP_PRIOR_KRW=9954.18210375      # 회원 밖 원가만: 외부 직접 왕복 + 회원 아닌 REAL 세션의 epoch 이후 매수(지금까지 0)
   TRIAL_COST_CAP_EPOCH=2026-11-28T00:00:00+09:00
   TRIAL_COST_CAP_FEE_RATE=0.0025
   TRIAL_COST_CAP_MEMBERS=LIVE:215,DYNAMIC:94
   TRIAL_COST_CAP_NON_MEMBERS=REJECT
   ```
   - 서버의 compose 파일이 이 저장소 원문과 다르면, 같은 전달 줄을 그 파일에 넣는 것이 배포 단계의 확인 항목이다.
   - 회원의 매수는 DB에서 직접 세므로 `prior-krw`에 다시 넣지 않는다. 넣으면 이중으로 센다. 이중 계산은 안전한 쪽이지만 한도를 낭비한다.
   - #215·#94는 2026-11-29 생성이라 epoch 조건을 만족한다. #204~#214를 회원으로 넣으면 기준 시각 이후 생성이라 통과하지만, 그 원가가 `prior`에도 들어 있으면 이중 계산이 된다.
3. 재기동 뒤 확인할 것:
   - 기동 로그의 활성 줄
   - 회원 세션 상태·지문 불변
   - 현재 DB 기준 누적 상한(감시기의 `worst_total`과 같은 범위인지)
4. DYNAMIC#94 시작은 기존 감시·종료 절차로 진행한다. 이 후보는 그 안의 한도를 앱 안에서 강제할 뿐이며, 감시·정지·잔량 대조를 대신하지 않는다.
5. 재기동 시점: LIVE#215가 실행 중이면 재기동하지 않는다. #215 종료와 대조가 끝난 뒤, 배포 절차와 단계별 확인에 따라 진행한다.

## 6. 파일

- `candidate-1b719645..7afb5df5.patch`: 후보 2커밋 원문
- `runs/`: `candidate-head.txt`, `base-head.txt`, `cand-r3/`, `base-r3/`, `adj-r1/`, `summary.txt`
- `SHA256SUMS`: 이 폴더 파일의 체크섬
