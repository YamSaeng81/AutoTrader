# FD10 3차 — 격리 환경 스케줄러 지연·회복 실측 (2026-12-21)

- 기준 커밋: `20e16347` (project-review-architecture-strategy HEAD) 위 시험 1건 추가, 프로덕션 코드 변경 0
- 시험: `web-api/src/test/java/com/cryptoautotrader/api/observability/Fd10SchedulerIsolationRecoveryTest.java`
- 구성: `SchedulerConfig`와 같은 2풀(일반 `taskScheduler` 8, `criticalTaskScheduler` 4) — 둘 다 `ObservingThreadPoolTaskScheduler`, 공용 `SchedulerObservabilityRegistry`(+`SimpleMeterRegistry`), 다중 스케줄러 `RuntimeMetricsBinder`
- DB·네트워크·SSH·push·배포 0회

## 실행

```
.\gradlew.bat :web-api:test --offline --tests "com.cryptoautotrader.api.observability.Fd10SchedulerIsolationRecoveryTest" --tests "com.cryptoautotrader.api.observability.SchedulerObservabilityTest" --tests "com.cryptoautotrader.api.observability.RuntimeObservabilityIntegrationTest"
```

결과: BUILD SUCCESSFUL, 15건 통과(신규 4 / 1.63초, SchedulerObservabilityTest 9, RuntimeObservabilityIntegrationTest 2), 실패 0.

## 실측 값 (목표 주기 50ms, 위 1회 실행의 stdout)

| 시나리오 | 항목 | 실측 | 기준 |
|---|---|---|---|
| G2 일반 풀 포화 격리 | 일반 풀 active / 대기열 | 8/8, 1 | 포화 = 8 |
| | critical 틱 수 | 12 | ≥10 |
| | critical 평균 / 최대 지터 | 5ms / 11ms | 최대 ≤150ms |
| | Registry critical maxIntervalLagMs / 일반 running | 11ms / 8 (완료 0) | 독립 기록 |
| G3 지연 주입 | 정상 틱 간격(종료→다음 시작) | 60ms | — |
| | 주입 지연 틱 소요 | 184ms (180ms sleep) | ≥180 |
| | 지연 후 다음 틱까지 | 61ms | ≤200ms |
| G3 예외 주입 | 예외 후 다음 틱까지 | 61ms | ≤200ms |
| | runCount / errorCount / lastError | 11 / 1 / IllegalStateException | 오류 1 |
| | maxDurationMs / lastDurationMs | 184 / 0 | 회복 후 정상 소요 |
| | Micrometer `scheduler.task.error` / `scheduler.task.duration` count | 1 / ≥10 | 일치 |
| 용량 메트릭 | taskScheduler active/pool/core/queued | 8/8/8/1 | active==pool |
| | criticalTaskScheduler active/pool/core/queued | 1/1/4/0 | active<core |
| 종료 | 블로킹 작업 인터럽트 / 두 풀 종료 / 남은 스레드 | 8 / true,true / 0 | 누수 0 |

## 판정과 한계

- 일반 풀 8 스레드가 모두 막혀도 분리 풀의 핵심 안전망 주기는 유지되고(최대 지터 11ms), 일시 지연·예외 뒤 다음 틱이 한 주기 안에 회복되며 Registry·Micrometer 값이 정확히 갱신된다.
- **로컬 격리 축소 주기(50ms) 실측이며 운영 5초/60초 실주기·실제 거래소 RTT와는 구분된다.** 운영 지연은 운영 메트릭(`scheduler.task.interval.lag.ms` 등)으로 따로 확인해야 한다.
- 시험 한정 차이: 정리 속도와 누수 판별을 위해 스레드 이름 앞에 `fd10-`를 붙이고 `waitForTasksToCompleteOnShutdown=false`, 대기 2초로 바꿨다(운영은 true, 30초/20초). 그래서 종료 시나리오는 인터럽트 경로만 증명하고 운영의 "완료 대기" 경로는 증명하지 않는다.
- `RuntimeMetricsBinder.bindTo`는 스케줄러 풀 게이지를 등록하지 않는다. 풀 용량 값은 `snapshotSchedulerPools()`로 확인했다.
- 지터·회복 수치는 실행마다 몇 ms씩 달라진다. 단언 기준(150ms)은 50ms 주기의 3배로 여유를 두었다.
