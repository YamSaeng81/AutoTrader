# Claude 독립 검토 — #95 캐시 숫자 초과·tick 롤백, 분모 24, #203 계약 (12-08)

지시: [morning-check-20261208/CLAUDE_NEXT.md](../morning-check-20261208/CLAUDE_NEXT.md). 고정 소스 `581994e630a84910d8409d9388114c87774482f1`.
서버·DB·계좌 조회, 세션·임대·주문 제어, 배포·재기동, 텔레그램, 전체 회귀, jar/FE 빌드: **모두 0건**. 제품 코드 수정 0. Codex의 소스·시험·계획·PROGRESS·인계 파일은 건드리지 않았다.
입력은 Codex가 이미 회수한 `../morning-check-20261208/*.json`뿐이다. 원본 파일과 집계기는 그대로 두었다.

## 1. 원인 — 독립 대조

| 위치 (581994e6) | 사실 |
|---|---|
| `DynamicTradingService.tick()` → `self.processTick` | `@Transactional`(REQUIRED) — tick 하나가 트랜잭션 하나다 |
| `loadCandles` (L2599) | `fetchWithCache`를 부르고 `catch (Exception)` → `List.of()` 반환 |
| `MarketDataSyncService.fetchWithCache` (L192) | `@Transactional`(REQUIRED, 참여). REST 실패만 `try/catch`로 잡고(L225-230), `upsertService.upsert`(L233)는 잡지 않는다 |
| `MarketDataUpsertService.upsert` | `@Transactional`(REQUIRED, 참여). javadoc의 "코인별 짧은 트랜잭션"은 호출자에게 트랜잭션이 **없을 때**(`syncMarketData`)만 맞다. DYNAMIC 경로에서는 tick 트랜잭션에 참여한다 |
| `V13` `market_data_cache` | open/high/low/close/volume 모두 `NUMERIC(20,8)` → 절댓값 10^12 미만 |

실패 순서: upsert의 배치 실행이 DB 오류를 내면 → 참여 중인 두 프록시(upsert, fetchWithCache)가 예외를 통과시키면서 **전역 rollback-only**로 표시한다 → `loadCandles`가 예외를 잡아도 표시는 지워지지 않는다 → PostgreSQL 연결은 25P02 상태가 되어 같은 tick의 남은 코인 캐시 읽기(`findMaxTime` 등)도 모두 실패하고 각각 빈 배열로 처리된다(첫 실패 로그의 "5종 조회0") → tick 끝 커밋에서 `UnexpectedRollbackException`. **두 메커니즘이 따로 있다**: (a) Spring 전역 rollback-only 표시(DB 종류와 무관 — H2에서도 재현됨), (b) PostgreSQL 연결 단위 25P02(같은 tick의 나머지 읽기를 막음). `noRollbackFor`로 (a)만 피하면 (b)가 남는다.

**넘친 열 = volume: 추정(확정 아님).** 근거는 소거법이다. 같은 배치의 가격 4개 열은 KRW-XEC 가격(0.01원대)이라 10^12에 닿을 수 없다. XEC의 1시간 거래량이 10^12개면 약 140억 원 규모로, 급변 시간대에는 있을 수 있는 크기다. 하지만 PG 로그에 열 이름이 없고 해당 행 값도 회수하지 않았으므로 확정하지 않는다.

**실패 주기(관측만, 메커니즘 미확인):** 260건은 UTC 11·12·13·15·16·17·18·20시에 몰려 있다. 각 덩어리는 :00~:29 또는 :30~:59의 30분(약 29회)이고, 12시는 60분 내내다. `FULL_BACKFILL_RETRY_MINUTES = 30`과 길이가 맞지만, 메모리에 있는 냉각 시각은 롤백되지 않는다. 그래서 어느 수집 창에 넘친 봉이 들어갔는지는 이 자료만으로 결정할 수 없다. 회수한 tick별 수집 로그가 첫 실패뿐이라 미확인으로 둔다.

### 한쪽만 고칠 때 남는 것

| 가설 | 남는 결함 | 근거 |
|---|---|---|
| **숫자 범위만 확장** (volume 등 `NUMERIC` 확대) | 이번 값만 저장된다. 다른 upsert DB 실패(NOT NULL·잠금 시간 초과·교착·연결 오류·다음 범위 초과)는 그대로 tick 전체를 rollback-only로 만든다. 그 tick의 전략 로그·평가 결과·보호 매도 판정 쓰기까지 함께 사라진다. 또 `candle_data`(V1)도 같은 `NUMERIC(20,8)`이라 백테스트 수집에 같은 값이 들어가면 실패한다(별도 경로). | 독립 시험 2 |
| **격리만** (REQUIRES_NEW/세이브포인트 + 포착) | tick은 커밋된다. 그러나 batch 단위 원자성 때문에 넘친 **1행 때문에 그 코인의 정상 496행도 저장 0행**이다. 같은 입력이면 다음 tick·60초 동기화도 같은 행에서 다시 실패한다(재수집·오류 로그 반복). 캐시가 진행하지 못하면 그 코인은 오래된 캐시나 전량 재수집에 기대고, 신선도·캔들부족 판정으로 계속 제외될 수 있다. REQUIRES_NEW는 tick이 연결 1개를 쥔 채 연결을 하나 더 요구하므로 연결 풀 고갈 위험도 새로 생긴다(세이브포인트 NESTED는 JPA 트랜잭션 매니저에서 지원 여부를 따로 확인해야 함). | 독립 시험 1 |

→ 두 가지를 모두 해야 한다. ① 값 범위(열 확대 또는 저장 전 검증과 행 단위 제외) ② 캐시 쓰기 실패를 업무 트랜잭션에서 격리. 동시 upsert(5-g)·보호 매도·주문 및 로그 커밋 회귀는 Codex 후보에서 확인한다.

### 독립 시험 (최대 2건 중 2건 실행)

[ClaudeCacheFixResidualTest.java.txt](ClaudeCacheFixResidualTest.java.txt). 별도 작업 사본 `D:/tmp/claude-cache-review-581994e6`(HEAD=581994e6, 시험 파일 1개만 추가)에서 `gradlew --offline :web-api:test --tests …ClaudeCacheFixResidualTest`, JDK 17.0.12, `TEST_NET_GUARD=on`으로 실행했다. 결과는 **tests 2 / failures 0 / errors 0 / skipped 0**, BUILD SUCCESSFUL이다 ([residual-test.xml](residual-test.xml), [residual-build.txt](residual-build.txt)). Codex 재현 2건(정상 대조·오염 재현)은 반복하지 않았다.

1. `isolationOnly_…` — 시험 전용 REQUIRES_NEW 래퍼(제품 코드 아님)로 497행 중 1행만 10^12로 넣고 2 tick 반복했다. 업무 쓰기 4/4 커밋, 실패 2/2 반복, 캐시 **0행**.
2. `widenOnly_…` — volume을 `NUMERIC(38,8)`로 넓히자 497행이 저장됐다. 이어서 NOT NULL 위반(다른 DB 실패의 대표)을 내고 호출자가 잡았지만 `UnexpectedRollbackException`이 났고, 업무 쓰기 0행.

한계: H2와 `DataSourceTransactionManager` 기반이며 JPA 매니저·PostgreSQL 25P02 연쇄를 재현하지 않는다. 시험 통과는 "잔여 결함이 있다"는 주장의 근거일 뿐, 어떤 수정안이 옳다는 검증이 아니다.

## 2. 분모 119 / 95 정리

[tick_attribution.py](tick_attribution.py)는 기존 `gate-diagnostics.json`만 읽는다. 이것으로 만든 [tick-attribution.json](tick-attribution.json)에서 실패 260건은 모두 SCANNING tick 줄에 1:1로 대응한다(2초 이내).

| UTC 시 (KST) | 원장 청구 | 전략 로그 | 차이 | 실패 tick 안의 판단 수 | 실패 tick 수 |
|---|---|---|---|---|---|
| 07–10 (16–19) | 32 | 32 | 0 | 0 | 0 |
| 11 (20) | 7 | 4 | **3** | 3 (11:00:49) | 29 |
| 12 (21) | 5 | 0 | **5** | 5 (12:00:18) | 59 |
| 13 (22) | 9 | 8 | **1** | 1 (13:30:57) | 29 |
| 14 (23) | 9 | 9 | 0 | 0 | 0 |
| 15 (00) | 6 | 6 | 0 | 0 (실패 구간에 평가 tick 없음) | 27 |
| 16 (01) | 7 | 2 | **5** | 5 (16:00:16) | 29 |
| 17 (02) | 7 | 2 | **5** | 5 (17:01:08) | 29 |
| 18 (03) | 7 | 6 | **1** | 1 (18:30:39) | 29 |
| 19 (04) | 6 | 6 | 0 | 0 | 0 |
| 20 (05) | 6 | 2 | **4** | 4 (20:00:23) | 29 |
| 21–23 (06–08) | 18 | 18 | 0 | 0 | 0 |
| **합** | **119** | **95** | **24** | **24 (평가 tick 7개)** | **260** |

- 차이 24는 평가 tick 7개 안의 판단 수 합과 시간대별로 정확히 맞는다. 커밋된 tick의 판단 합은 95로 전략 로그 95와 같다.
- **원장 청구 ≠ 전략 실행·저장 성공.** 청구는 REQUIRES_NEW로 따로 커밋되어 tick 롤백 뒤에도 남았다. 이 24건의 전략 로그는 롤백됐다.
- 스캔 요약 줄의 카운터는 이 7 tick을 `HOLD=n`으로 셌다. 하지만 그 계산은 같은 tick에서 5종 안팎이 `캔들부족`(캐시 읽기 실패 → 빈 배열)인 오염된 트랜잭션 안에서 이뤄졌고, 저장되지 않았다. 그러므로 **24건을 HOLD나 정상 무신호로 분모에 넣지 않는다.**
- **코인별 결과는 미확인이다.** 요약 줄에는 개수만 있고 코인 이름이 없으며, 원장 행의 코인별 대조는 회수 자료에 없다.
- 15시 실패 27건은 평가 tick(:00/:30) 밖이라 청구 손실은 0이다. 다만 그 시간대의 보호 판정·로그 쓰기도 같은 방식으로 롤백됐다고 봐야 한다(포지션 0이라 금전 영향은 없었다고 판단한다. 실제 보유 여부는 README의 "보유0" 근거를 따른다).

### 소비된 봉과 롤백된 봉을 가르는 최소 필드 제안 (`evaluation_attempt`)

| 필드 | 값 | 쓰는 시점 |
|---|---|---|
| `outcome` | `PENDING`(청구 시) → `COMMITTED` / `POLICY_SKIPPED` / `ROLLED_BACK` | 청구 = PENDING. 업무 tick 커밋 직후 `afterCommit` 동기화에서 COMMITTED/POLICY_SKIPPED. `afterCompletion(STATUS_ROLLED_BACK)`에서 별도 REQUIRES_NEW로 ROLLED_BACK |
| `outcome_at` | timestamptz | 위와 같음 |
| `outcome_reason` | 짧은 코드 (예: `CACHE_DB_ERROR`, `UNEXPECTED_ROLLBACK`, 정책 사유 코드) | 위와 같음 |

PENDING이 남은 행(프로세스 종료 등)은 "결과 미확인"으로 따로 센다. 정책 소비(POLICY_SKIPPED)만 정상 무신호 분모에 들어간다. 중복 방지(재기동 뒤 재평가 금지)는 지금처럼 청구 행의 존재로 유지한다. ROLLED_BACK 봉을 다시 평가할지는 별도 정책 결정이다.

## 3. #203 계약 (581994e6 대조)

- `LIMITED_TEST_STRATEGIES = Set.of("DAILY_SMA20")`. 판별은 **세션 ID가 아니라 전략 이름**이다.
- 수동 `startSession`(L538): `CREATED && started_at == null`일 때만 허용하고, 아니면 `SessionStateException`을 던진다(예외라 상태·시각이 그대로 남음).
- 자동 `restartAfterExchangeRecovery`(L583): 제한시험이면 `null`을 반환해 `EMERGENCY_STOPPED`와 최초 `started_at`이 유지된다. 일반 세션은 `startLocked`가 `started_at = now`로 덮는다.
- 복구 대상 목록 `exchangeStoppedSessionIds`는 **메모리**에만 있다. DOWN 이후 컨테이너가 재기동되면 일반 세션의 자동 복구 대상도 사라진다.
- `isPreStartLimitedTest`(MarketDataSyncService L122)는 시작 전 제한시험의 BTC H1만 동기화한다.
- 12-08 로그의 "제한시험이다 — 자동 재시작하지 않는다"는 L584 문구와 같다 → 코드 계약대로 동작했다.

기존 #203을 다시 켜는 명령이나 DB 수정안은 만들지 않았다.

### 새 일반 실전 운용을 함께 돌리려면 바뀌는 것 (설계 표만)

| 영역 | 현재 계약 | 함께 운용하려면 | 결정 주체 |
|---|---|---|---|
| 전략 분류 | `DAILY_SMA20`이면 **모든** LIVE 세션이 제한시험(재개·자동 복구 불가) | (a) 일반 운용에 다른 전략 이름(예: 같은 로직의 별도 이름)을 등록하거나, (b) 판별 기준을 "세션 ID / `limited_test` 플래그"로 바꾼다. (b)는 2026-11-01 총괄 수용 사항을 바꾸는 일이다 | 사용자 |
| 세션 생성 | `createSession`에 DAILY_SMA20 생성 차단은 없다 → 새로 만들면 1회만 시작할 수 있는 또 하나의 제한시험이 된다 | 일반 운용 전략으로 만들지, 제한시험 2차로 만들지 명시 | 사용자 |
| 자동 복구 | 일반 세션은 거래소 복구 뒤 재시작하고 `started_at`을 덮는다. 대상 목록은 메모리라 재기동 시 사라진다 | 일반 운용의 복구 정책(자동/수동), 목록 영속화 여부 | Codex 설계 → 사용자 |
| 자금·동시 실행 | `checkSessionAllocation`, `MAX_CONCURRENT_SESSIONS`, #95 회원 구성 203/215/94/95 | 새 세션 금액·회원 등록, #203 정지 금액 해제 여부 | 사용자(금액) |
| 데이터 동기화 | 시작 전 제한시험 BTC H1 특례(N08) | 일반 세션은 RUNNING 기준 동기화 — 추가 변경 없음으로 보이나 확인 필요 | Codex |
| 감시·보고 | #203 기준 56일 창·N03 헤더, 제한시험 분모 | 새 세션 ID의 감시 대상 추가, 제한시험 분모와 분리 | Codex |
| 비상정지 범위 | `onExchangeDown` → `emergencyStopAll`(실전 전체) | 정책은 그대로 두되 일반 세션 복구 경로를 시험 | Codex |

## 실행·미실행 요약

- 실행: 고정 소스 정적 대조, 기존 증거 재집계 1회(로컬 파일만), 독립 H2 시험 2건(통과 2).
- 미실행: 운영 조회·제어 전부, PostgreSQL 실측, 전체 회귀, 빌드 산출물, 수정안 구현.
- 추정: 넘친 열 = volume, 30분 실패 주기의 메커니즘, 15시 금전 영향 없음.
- 미확인: 24건의 코인별 결과, 넘친 봉의 시각과 값.
