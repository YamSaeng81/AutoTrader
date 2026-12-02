# Claude 제출 — 12-02 감시 보호 구현과 통합 후보 (1→2→3)

지시: [review-claude-followup-20261202/CLAUDE.md](../review-claude-followup-20261202/CLAUDE.md). 기준: [REVIEW](../review-claude-followup-20261202/REVIEW.md).

**운영 SSH·DB·계좌·세션 제어·배포·OS 서비스 등록 0.** 로컬 도커는 격리 PG에만 썼다(아래 §4). 전체 회귀·jar·FE 최종 build는 하지 않았다(Codex 통합 묶음).

## 요약

| 항목 | 결과 | 근거 |
|---|---|---|
| **1 HISTORY_SQL** | 새 감시 사본에서 주문은 `(state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE`, 포지션은 `(status = 'CLOSED') IS NOT TRUE`로 바꿨다. 회계·정리 대기 조건은 그대로다. 고정 V96 격리 PG 새 1묶음 **12/12** 기대 일치. 수정 전 SQL은 6건의 잘못된 상태를 통과시켰다 | [h1-history-monitor/](h1-history-monitor/README.md) |
| **2 제품 lease** | 후보 `edfbc512`(46e78907 위 2커밋). 메모리 임대, 기동마다 UUID, 단조 TTL 90초. `reserveForBuy` ①-5(누적 한도 뒤)와 ④-0(차감 직전)에서 판정한다. H2 7/7(설정 2·API 4·지문 1), 격리 PG 실제 예약 경로 **12/12** | §2, [lease 패치](lease-46e78907..edfbc512.patch) |
| 2 감시 연결 | 새 사본에 `lease_api.py`·`lease_keeper.py`를 두고 `cont_monitor.py`에 선택 훅을 넣었다. `safe_api.py`는 바이트 그대로다. 새 시험 **13/13**, 기존 `test_cont` 34/34, R1 7/7 | [h1-history-monitor/](h1-history-monitor/README.md) |
| **3 통합** | **`db064fbd`** = 46e78907 + dea4d141·cdd901f8·248e44a6·56af1fe6·edfbc512 병합 + 시험 2커밋. 27개 파일 블롭이 각 후보와 같다. 직접·영향 시험은 backend 아래 표, GRID/복합 48/48, FE tsc rc0·화면 48/48 | §3 |

원격 push(확인 `git ls-remote`):

- `integration/supervised-dynamic-46e78907` = `db064fbdc0eae9cf192a8cb5dd736a7cbe2c0b9f`
- `candidate/supervision-lease-46e78907` = `edfbc512579d85ad5820ce0c1db95347c886d819`

## 2. 제품 lease 계약 (`SupervisionLease`)

**설정** `trading.supervision-lease.*`:

| 키 | 값 |
|---|---|
| `members` | `DYNAMIC:<id>`(LIVE도 형식상 허용) |
| `holder` | 갱신할 수 있는 감시자 이름 1개 |
| `review-pin` | 소문자 16진 64자 |
| `settle-grace-seconds` | 60~3600 |

- 설정이 **전부 비면 비활성**이고 기존 동작 그대로다.
- **일부만 있거나 형식이 틀리면 `CONFIG_INVALID`**다. 이때는 회원을 판정할 수 없으므로 회원 밖(#203 포함) 실자금 신규 매수도 거절한다(TrialCostCap과 같은 원칙). 매도·청산·정지는 막지 않는다.
- 제품 소스에 94를 넣지 않았다.

**판정**:

- 계좌 잠금 안에서 ①-4 시험 누적 한도 **뒤**, 등록 풀·손실·여력 **전**(①-5)에 본다. 차감 직전(④-0)에 다시 본다.
- 거절 코드는 `SUPERVISION_LEASE_ABSENT`·`_EXPIRED`·`_CONFIG_INVALID`다. 거절하면 차감·의도·슬롯이 모두 0이다(PG ②④⑦⑧⑩⑪).
- 한도 거절이 먼저다(PG ⑨: `TRIAL_COST_CAP_REACHED`).
- 매도·보호 청산은 이 경로를 지나지 않는다. PG ⑫에서 만료 상태에서도 CLOSING 전환과 매도 의도 1건이 만들어졌다.

**임대**:

- backend 메모리에만 있다. `productBootId`는 기동 때 UUID로 만든다.
- 기한은 `System.nanoTime` 기준이고 시험에서는 주입한 시계를 쓴다.
- V97·DB 표는 없다. 재기동하면 임대 없음으로 시작한다(PG ③).
- 단일 인스턴스는 기존 `SingleInstanceGuard`(DB advisory lock)가 전제다. 다중 backend는 지원하지 않는다.

**API**(기존 Bearer 인증. 인증이 없으면 401):

- `GET /api/v1/trading/supervision-lease`
  - 보여 주는 것: 활성, 설정 유효/문제, `productBootId`, holder, 대상별 유효·남은 ms·연속 실패·마지막 코드.
  - 보여 주지 않는 것: 검토 핀·토큰·주문 원문.
  - GET을 반복해도 임대가 생기지 않는다(API 시험).
- `POST /api/v1/trading/supervision-lease/renew`
  - 본문은 `{target, holder, productBootId, pin, ttlSeconds}` 정확히 5키다.
  - TTL은 JSON 정수 1~90만 받는다. boolean·`90.0`·문자열·null·범위 밖·키 누락/추가·배열은 400이다.
  - 상태 거절은 409다.
  - 핀은 설정값과 상수 시간으로 비교한다. 요청값을 기대값으로 쓰지 않는다.
  - 다른 holder·다른 기동 ID는 거절한다(PG ⑦·③). 거절은 기존 기한을 바꾸지 않는다(연장 0).

**최초 부여**(살아 있는 임대가 없을 때) 조건은 대상이 REAL이고 조용한 것이다. 아래 중 하나라도 있으면 `NOT_QUIET`다(PG ⑥):

- 종결되지 않은 주문(NULL·목록 밖 포함)
- 회계 대기
- 정리 대기
- OPEN/CLOSED 밖 포지션(NULL·CLOSING 포함)

OPEN 보유와 CLOSED 잔량 양수는 부여한다.

**갱신**:

- 진행 중 의도·체결은 허용한다(PG ⑤·⑪).
- 아래가 있으면 `SETTLEMENT_STALE`다. 이때 기존 기한은 유지한다(PG ⑤).
  - 유예보다 오래된 미종결·회계 대기·정리 대기·CLOSING
  - 판정 불가 포지션
- 기준 시각은 DB `CURRENT_TIMESTAMP`다.

**잠금·롤백 검토**:

- 예약은 DB 계좌 잠금을 쥔 채 메모리 모니터를 잠깐 잡는다(DB→메모리).
- 갱신은 DB 조회를 모니터 밖에서 끝내고, 모니터 안에서는 메모리만 바꾼다. 모니터를 쥔 채 DB를 기다리지 않으므로 교착이 없다.
- 예약은 메모리 임대를 바꾸지 않으므로 롤백해도 되돌릴 것이 없다.
- 성공 응답은 DB 검사와 메모리 반영이 모두 끝난 뒤에만 돌려준다.
- 검사 도중 기한이 지나면 되살리지 않는다(`EXPIRED`, 최초 부여 조건으로 다시 요청).
- PG ⑪ 결과:
  - 계좌 잠금 대기 중 만료된 예약은 거절됐다.
  - 동시 최초 부여 8건 → 부여 1건·갱신 7건으로 임대 1개(renewCount 8)가 됐다.
  - 갱신과 동시에 낸 매수 3건은 모두 승인됐다.

**범위와 한계**(지시대로 구분):

- 재부팅·backend 재기동 직후 회원 신규 예약은 **0**이다(옛 임대 없음, 옛 boot 거절).
- 감시가 동시에 소실되면 마지막 갱신에서 **최대 90초 동안** 예약이 승인될 수 있다.
- 이 관문은 **예약 단계**에서만 작동한다. 이미 승인됐지만 아직 제출되지 않은 의도를 소급해서 취소하지 않는다. 공백 0이나 제출 단계 보장으로 쓰지 않는다.
- 갱신 실패만으로는 정지하지 않는다. 기존 감시 정지 사유(WATCHDOG_LOST·PIN_CHANGED 등)는 그대로다.
  - 예: backend만 재기동되면 기존 감시기의 `PIN_CHANGED`(StartedAt 변경)가 이전처럼 정지 POST를 낸다.
  - 이 기존 경로는 이번에 바꾸지 않았다.

**배포 설정 제안**(Codex 결정, 이번 미변경):

`docker-compose.prod.yml` backend env에 기존 trial-cost-cap과 같은 형식으로 4줄을 추가한다. 비면 비활성이다.

```
TRADING_SUPERVISIONLEASE_MEMBERS: ${SUPERVISION_LEASE_MEMBERS:-}
TRADING_SUPERVISIONLEASE_HOLDER: ${SUPERVISION_LEASE_HOLDER:-}
TRADING_SUPERVISIONLEASE_REVIEWPIN: ${SUPERVISION_LEASE_REVIEW_PIN:-}
TRADING_SUPERVISIONLEASE_SETTLEGRACESECONDS: ${SUPERVISION_LEASE_SETTLE_GRACE_SECONDS:-}
```

- 배포 인수 때 확인할 것: GET의 `enabled=true`·`configValid=true`·대상 `DYNAMIC:94`, 기동 로그의 활성 줄, 1인스턴스.
- 감시기에는 운영자가 GET으로 읽어 수용한 `productBootId`와 커널 boot_id를 수동으로 기록한다.

## 3. 통합 후보 `db064fbd`

**병합 구성**:

| 병합 | 대상 |
|---|---|
| 3f97e149 | dea4d141(API 오류 코드, 조상 fae270f3 시험 포함) |
| b4775af6 | cdd901f8(상세) |
| 2d3e82d6 | 248e44a6(STRICT/목록) |
| f383c1a6 | 56af1fe6(복합 GRID, 조상 7ec8ec6c 의도적 실패·1de7de28 영향 시험 포함) |
| 6ec7a16a | edfbc512(lease) |

- 충돌은 0이다.
- 통합 diff의 27개 파일이 모두 해당 후보의 블롭과 같고, 파일 집합도 같다. 중복 변경은 없다.
- 그 뒤 시험 2커밋을 더했다([패치](integration-only-6ec7a16a..db064fbd.patch), 순서는 [integration-first-parent.txt](integration-first-parent.txt)).

1. `fcf7740f` — 단독 GRID 회귀를 **성공하는 특성 시험**으로 바꿨다.
   - 단언: 지속 인스턴스 HOLD, 새 인스턴스 BUY.
   - `voteComponent` 재기동 무관 시험을 추가했다.
   - 복합 재기동 동일성 단언(`CmiV2GridCompositeImpactTest`)은 바꾸지 않았다.
   - 원래 실패 증거는 7ec8ec6c와 [r3 runs](../claude-followup-20261202/r3-grid-composite/README.md)에 그대로 있다. disable·제외는 하지 않았다.
2. `db064fbd` — `DynamicEntryLimitsTest`가 0e1d2a02 지문 `ea1ed76bc345`을 고정하고 있어 통합에서 실패했다([원문 r1](product-runs/integ-web-r1/TEST-com.cryptoautotrader.api.service.DynamicEntryLimitsTest.xml)).
   - 원인: GRID 후보가 모든 엔진 지문에 `composite.gridComponentLevelDedup=false`를 더했다.
   - 처리: 0e1d2a02 고정값은 그대로 두었다. 저장된 지문 원문에서 **그 한 줄만 빼면 `ea1ed76bc345`과 같다**는 것을 단언으로 증명했다. 통합 값 `ccb8eda3bf0d`은 따로 고정했다.

**지문 계약 대조**(`RulesetRegistry`. 기존 원칙은 "진입·거동을 바꾸는 값만"):

| 키 | 계약 |
|---|---|
| `composite.gridComponentLevelDedup=false` | `base()` 공통이라 LIVE·DYNAMIC·PAPER 지문이 **모두** 바뀐다. #203은 지문이 바뀌어도 신호는 같다(R3 제출의 판정 그대로이며, 이번에 운영 #203 전략을 다시 확인하지는 않았다). #94는 배포 시점을 기준으로 과거/새 운용 구간을 지문으로 나눈다 |
| `entry.supervisionLease=REQUIRED` | **설정 회원 실자금 세션만** 갖는다. 설정이 무효면 `CONFIG_INVALID`(모든 실자금). 비활성·회원 밖·PAPER는 키가 없어 지문이 그대로다(#203 불변). holder·기동 ID·갱신 시각·임대 유효 여부는 넣지 않는다. 지문 시험에서 부여·거절 뒤에도 해시가 같았다 |
| 비교: TrialCostCap | 누적 예산이라 지문 밖이다(기존 계약). 바꾸지 않았다 |
| rollback | 이전 jar로 되돌리면 두 키가 사라져 지문이 이전 값으로 돌아간다. 그 구간은 **임대 보호가 없다**(신규 매수가 감시 없이 가능). 지문으로 구간을 구분할 수 있다 |

**시험 결과**(통합 트리, 격리 PG `lease-pg-20261202` 새 DB V1~V96 Flyway):

| 범위 | 결과 | 원문 |
|---|---|---|
| backend 직접·영향 20클래스 | r1: 146건 중 실패 1(위 지문 고정)·skip 9(`LiveOneEntryLimitPgTest`의 환경 변수 `OE_PG_URL` 미설정) → r2: 두 클래스 23/23·9/9. 나머지 18클래스 114/114 | [integ-web-r1](product-runs/integ-web-r1/), [r2](product-runs/integ-web-r2/) |
| lease PG(통합 트리) | 12/12 | integ-web-r1 |
| GRID·복합(strategy-lib·core-engine) | GridVoteStateRestartReproTest 3/3, GridStrategyLevelReleaseTest 4/4, CmiV2GridCompositeImpactTest 7/7, CompositePresetParity 7/7, EmaDeadband 5/5, CompositeStrategy 15/15, StrategySelector 7/7 | [integ-grid-core](product-runs/integ-grid-core/) |
| FE | `npm ci`(기존 lockfile, 변경 0) 뒤 `tsc --noEmit` rc0. strategies·session-detail·session-dynpastref 화면 **48/48** | [fe](product-runs/fe/) |

**backend 20클래스 목록**:

- lease 4: Config·Api·Fingerprint·Pg
- 지문: RulesetRegistryComposition·RulesetFingerprint
- 예약/한도: CapitalPoolLimit·ConcurrentEntryCap·DynamicEntryLimits·DynamicPoolReservation·TrialCostCapPg·TrialCostCapReadApi·TrialCostCapReadPg·LiveOneEntryLimitPg
- API 오류: ReadApiErrorStatus
- STRICT/목록: StrategyStrictDeprecatedAndListStatus·StrategyEnablementGate·StrategyControllerIntegration·StrategyLiveStatusRegistry·WalkForwardGateDisabledSessionCreation

**FE 실행 방식**:

- 화면 시험은 기존 `playwright.session-detail.config.ts`를 복제한 임시 설정으로 돌렸다(포트 3100, MSW 목, 백엔드 127.0.0.1:9).
- `testMatch`에 strategies만 더했다. 기본 설정의 3000번은 목 밖 요청이 다른 서비스로 갈 수 있어 피했다.
- 임시 설정 원문은 보존했고 트리에서는 지웠다.
- `npm ci`의 msw 후처리가 `public/mockServiceWorker.js`를 줄바꿈만 건드려 되돌렸다. 통합 트리 상태는 깨끗하다.

## 4. 실패·보완 이력 (원문 보존)

| 회차 | 내용 | 구분 |
|---|---|---|
| HISTORY r1 | `git archive`가 autocrlf로 CRLF 변환 → 마이그레이션 해시 불일치로 컨테이너 생성 전 중단. 다시 꺼낸 뒤 timescaledb 확장 미생성 | 시험기 |
| HISTORY r2 | 이미지 초기화 재기동 경합으로 접속 끊김 | 시험기 |
| HISTORY r3 | 12/12 | 채택 |
| lease H2 r1 | 갱신 SQL의 `make_interval`이 H2에 없음. 갱신은 거절 쪽으로 실패(DB 검사 실패 → 연장 0). DB 시각을 읽어 기준 시각을 파라미터로 넘기도록 수정(PG·H2 공통) | **제품 결함·최소 수정** |
| lease PG r1 | 9/12. ⑤⑪은 같은 세션의 두 번째 매수가 기존 `approveNewEntry`(세션당 미해결 제출 1건)로 `INTENT_REJECTED` → 시험기 기대 오류(제품 계약과 대조). ⑫은 비동기 매도 제출의 trade_log와 정리 경합(외래 키) → 정리 재시도 | 시험기 |
| lease PG r2 | 12/12 | 채택 |
| 통합 web r1 | 지문 고정 실패 1 → `db064fbd`. `LiveOneEntryLimitPgTest`는 환경 변수 누락으로 skip → r2에서 실행 | 기대값 계약 변경(R3) · 시험 환경 |

격리 PG:

- HISTORY는 일회용 `--network none` 컨테이너였고 실행 뒤 삭제했다.
- 제품 시험용 `lease-pg-20261202`는 127.0.0.1:15471 로컬 바인딩으로, 운영과 기존 로컬 DB는 건드리지 않았다. 제출 뒤 삭제한다.

## Codex 결정점

1. lease를 실제로 켤 때:
   - compose 4줄 추가 여부
   - `review-pin`을 무엇의 해시로 둘지(제안: 검토한 배포 manifest의 SHA-256)
   - `settle-grace-seconds` 값(기존 감시 900초와 같게 둘지)
2. 감시 사본:
   - 핀 상수(PRODUCT·이미지·기동 시각)는 46e78907 배포값 그대로다. 통합 배포 뒤 manifest·핀을 새로 고정해야 한다.
   - 운영자가 수용한 `productBootId`/커널 boot_id를 실행 설정의 `lease`에 기록하는 절차가 필요하다.
3. 부분 설정 시 회원 밖(#203)까지 거절하는 원칙(TrialCostCap과 같음)을 유지할지.
4. 전체 회귀·jar·FE build(Codex 묶음).

`strategy_profitability_proven=false`. 체크섬: [SHA256SUMS](SHA256SUMS).
