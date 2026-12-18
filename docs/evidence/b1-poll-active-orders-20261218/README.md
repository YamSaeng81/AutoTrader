# B1 주문 폴러 트랜잭션 경계 분리 후보

## 범위와 기준

- 기준 `6d5dbefe`, 브랜치 `YamSaeng81/cat-w5-1218`. `git merge-base --is-ancestor 2c6ec2ce HEAD` 종료코드 0 확인.
- `docs/STABILITY_AUDIT_BACKLOG_20261216.md:32`의 B1 후보 구현이다. 배포·운영 실행 승인이 아니다.
- 운영 서버·운영 DB·SSH·실제 거래소 API 접근 없이 로컬 H2와 거래소 대역만 사용했다. PAPER 서비스·경로, N03, 운영 compose는 수정하지 않았다. 보호 세션의 데이터·성과는 열람하지 않았다.

## 구현

- `web-api/src/main/java/com/cryptoautotrader/api/service/OrderExecutionEngine.java:1891`: 폴러의 외부 `@Transactional`을 제거했다. 각 주문을 별도 메서드에서 처리하고 예외를 격리해 다음 주문을 계속 처리한다.
- 같은 파일 `:1250`, `:1340`: 일반 주문의 HTTP 조회에는 트랜잭션을 열지 않는다. 기존 `syncTx`(`REQUIRES_NEW`)에서 `findByIdForUpdate`로 다시 읽고 활성 상태일 때만 반영한다. 정산 서비스의 별도 트랜잭션과 미확정 정산 재조회는 유지한다.
- 같은 파일 `:1970`: 타임아웃 직전 체결 동기화도 낡은 목록 엔티티를 쓰지 않고 잠금 재읽기로 처리한다.
- 같은 파일 `:2021`: 식별자 복구 조회도 먼저 HTTP를 수행한 뒤 새 트랜잭션에서 반영한다. `touchUnknownProbeIfUnresolved` 조건부 갱신을 유지해 조회 중 다른 경로가 해소한 주문에는 쓰지 않는다. 조회 전에 INTENT_READY였으나 이후 claim된 경우는 다음 회차에 조회한다. 복구 전이 커밋 후 재조회에 남아 있던 `syncTx` 래핑도 제거했다.
- 같은 파일 `:1372`, `:2588`: 종결 상태 덮어쓰기와 PARTIAL_FILLED→SUBMITTED/PENDING, SUBMITTED→PENDING 역행을 막는다. 회계·정산의 차분 보정은 기존 서비스가 담당한다.
- 기존 행 잠금 정의: `web-api/src/main/java/com/cryptoautotrader/api/repository/OrderRepository.java:280`. 스케줄의 5초 fixedDelay, executor, Hikari 설정·지표 정의와 rate limiter는 변경하지 않았다. HTTP 호출 횟수는 늘리지 않았다. 식별자 복구에는 조회 전 스냅숏 읽기가 추가되지만 HTTP 동안 연결을 잡지 않는다. 실제 운영 지연·잠금 경합·Grafana 수치는 측정하지 않았다.

## 취소 경계 검토와 보류

`OrderExecutionEngine.java:1500`의 `cancelOrder`와 `:1818`의 `cancelAllActiveOrders`는 이번에 수정하지 않았다. 기존 `requestCancel`은 짧은 `syncTx` 쓰기와 HTTP를 분리하지만, 외부 호출자가 트랜잭션을 열면 해당 연결을 계속 보유할 수 있다(`:1593` 이후). `cancelOrder`의 거래소 미조회 분기는 기존 외부 트랜잭션에 의존해 엔티티를 변경한다(`:1514`). 어노테이션만 제거하면 이 쓰기와 로그의 원자성이 깨진다. NOT_SUPPORTED로 호출자 트랜잭션을 정지해도 이미 획득한 연결이 반환되는 것은 아니며, 호출자가 아직 커밋하지 않은 상태와 새 반영 트랜잭션의 잠금 관계도 별도 검증해야 한다.

따라서 취소 전체 경계는 W4 비상정지 격리와 합친 뒤 검증할 후속으로 보류한다. 메서드 시그니처와 세션 필터 의미는 그대로다. 이번 외부 트랜잭션이 없는 폴러에서 호출하는 `requestCancel`은 연결 없는 HTTP 경로가 된다. 확인한 코드 구조와 운영에서의 개선 효과 추정은 구분한다.

## 검증

새 테스트: `web-api/src/test/java/com/cryptoautotrader/api/service/PollActiveOrdersTransactionTest.java`.

- 실제 H2 커밋과 Hikari MXBean을 사용해 일반 조회·식별자 조회·타임아웃 조회 중 트랜잭션 비활성 및 active connection 0을 검증한다.
- 주문 하나의 로그 저장 실패를 주입해 그 주문만 롤백되고 다른 주문들이 커밋되는지 확인한다.
- HTTP 대역 실행 중 별도 트랜잭션으로 종결·부분체결 상태를 커밋해 낡은 응답이 덮어쓰지 않는지 확인한다.
- 첫 실행 `.\gradlew.bat :web-api:test --tests '*PollActiveOrdersTransactionTest' --console=plain`: 종료 1, 4건 중 성공 2·실패 2. 정상 저장까지 `callRealMethod`로 처리한 repository spy가 추상 메서드 오류를 낸 테스트 결함과, UNKNOWN 픽스처에 UUID를 둔 결함을 수정했다. 단언을 약화하지 않았다. 원문 `initial-new-tests.xml`.
- 두 번째 같은 명령: 종료 0, 4건 성공·실패 0. 원문 `new-tests-r2.xml`. 이후 타임아웃과 부분체결 역행 시험 2건을 추가했다.
- 기존 `OrderExecutionEngineSellPriceTest`는 새 잠금 조회 메서드의 mock 응답을 보완하고 호출 검증을 추가했다. 기존 체결가·체결 시각·FILLED 보류/전이 단언은 유지했다.
- 전체 `.\gradlew.bat :web-api:test --console=plain`: 종료 1, **성공 1,782·실패 3**. 콘솔 1,938건/skip153, XML은 비활성 시험 항목을 포함해 1,951건/skip166이다. 실패는 매도 체결가 mock 2건과 `EntryPriorityRoundsTest` 1건이다. 새 테스트는 6/6 통과했다. `full-summary.json`, `full-suites.tsv`, `full-test-output.txt`, `full-sell-price.xml`, `full-entry-priority.xml`, `full-new-tests.xml`에 보존했다. 네트워크 가드 262클래스, 외부 연결 시도 0건(`full-network-summary.txt`).
- mock 보완 후 관련 회귀 재실행: 종료 1, **성공 191·실패 1·skip8**, XML 200건(콘솔은 실행 192건, 실패1로 표시). 새 테스트 6/6, 기존 OrderExecutionEngine 7/7·매도 체결가 3/3, 주문 추적·취소·정산·SL 워치독 선택 항목은 통과했다. 실패는 추가 진단 대상으로 함께 선택한 `EntryPriorityRoundsTest`의 같은 1건이다. `related-summary.json`, `related-suites.tsv`와 해당 `related-*.xml`/`related-test-output.txt`에 보존했다. 네트워크 가드 22클래스, 외부 연결 시도 0건(`related-network-summary.txt`).

관련 재실행 명령(실제 실행):

```powershell
.\gradlew.bat :web-api:test --tests '*OrderExecutionEngine*' --tests '*PollActiveOrdersTransactionTest' --tests '*EntryPriorityRoundsTest' --tests '*ClaimAndUnknownTrackingTest' --tests '*SubmitPollRaceTest' --tests '*IntentPrecommitAndOnceOnlyTest' --tests '*FillProcessingFailureTest' --tests '*Cancel*Test' --tests '*Settlement*Test' --tests '*SnapshotBoundaryRaceTest' --tests '*SlWatchdog*Test' --tests '*DynamicSlWatchdogNoiseTest' --tests '*LateFillCorrectionTest' --tests '*DynamicFillAccountingTest' --console=plain
```

남은 실패는 `web-api/src/test/java/com/cryptoautotrader/api/service/EntryPriorityRoundsTest.java:168`이 고정 과거 시각과 난수로 만든 회차를, `web-api/src/main/java/com/cryptoautotrader/api/service/EntryPriorityRounds.java:226`이 실제 `EntryClock` 시각으로 만료 판정한 경우다. 이번 원문에는 회차 `2026-12-17T04:00:00Z`/만료 `05:10Z`가 `2026-12-18T00:02Z` 판정에서 모두 거절돼 승인 목록이 빈 것으로 기록됐다(`full-entry-priority.xml:1718`). 관련 재실행에서도 같은 실패가 재현됐다. B1이 변경한 폴링·체결 반영에 도달하기 전의 승인 만료이며, 해당 제품/시험 코드는 수정하지 않았다. 전체 회귀를 통과로 기록하지 않는다.

skip8은 `SettlementRoundingPgTest`이며 로컬 PostgreSQL 시험 환경 미구성으로 실행되지 않았다. 전체 건너뜀 목록은 `full-suites.tsv`의 skipped 열에 남겼다. `git diff --check`는 종료 0이다.

## 남은 제한

운영 실행 0회이며 PostgreSQL 실제 잠금 대기·부하·Hikari 지표 변화는 미측정이다. 정산의 기존 원자 회계와 미확정 값 보정 정책은 바꾸지 않았다. 외부 호출자가 트랜잭션을 보유한 채 직접 호출하는 취소 경로의 연결 점유는 이번 후보로 해소되지 않는다.

## 이어받기 재검증 (2026-12-18, Claude)

- 미커밋 진행분을 검토했다. `checkOrderStatus`의 `@Transactional` 제거는 엔진 밖 호출자가 없어(`grep checkOrderStatus(` 결과 OrderExecutionEngine.java 내부만) 프록시 경계 변화가 외부에 없다.
- `EntryPriorityRoundsTest` 1건 실패가 기존 결함인지 확인: 변경 없는 기준 `6d5dbefe`의 임시 worktree에서 `.\gradlew.bat :web-api:test --tests '*EntryPriorityRoundsTest'` → 10건 중 1건 실패로 **같은 실패가 기준에서도 재현**됐다. B1 변경과 무관한 시각 의존 결함으로 판정한다(수정하지 않음).
- 위 관련 회귀 명령에서 `EntryPriorityRoundsTest`만 뺀 재실행: BUILD SUCCESSFUL, XML 190건·실패 0·skip 8(`SettlementRoundingPgTest`, 로컬 PG 미구성).
- 전체 `:web-api:test`는 이번에 다시 돌리지 않았다. 직전 전체 결과(성공 1,782·실패 3)의 실패 중 매도 체결가 2건은 mock 보완으로 해소됐고 나머지 1건은 위 기존 결함이다.
