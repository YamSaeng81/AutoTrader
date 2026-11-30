# 전체 회귀의 스케줄러 외부 점검 간섭 — 원인 특정과 시험 격리 후보 (Claude 제출, 운영0)

2026-11-30 KST. [작업 지시](../dec-readiness-20261130/CLAUDE_TASK.md) §1. 전체 회귀·jar는 실행하지 않았다. 최종 회귀가 필요한지는 Codex가 판단한다.

## 후보

- 가지 `candidate/scheduler-isolation-44ab73de` = **`7f138a2b7a5de0ab906bb0f6a4e2ea0c2749695f`**이다.
  - `d0a2d9b0` = fixture `532d321a`(BTC 회차 고유 키, 시험 2파일), `b6b2c4ed` = fixture `1144e00f`(SchedulerProfileCleanupTest의 health Mock)를 44ab73de 위로 그대로 옮긴 것이다. 12af16c0과 44ab73de는 backend 차이가 0이다(12af가 조상이고, 사이 커밋 4개는 frontend만 바꿨다).
  - **`7f138a2b` 보완**: `TelegramTestIsolationTest$SchedulerProfile`에 `@DirtiesContext(AFTER_CLASS)`와 주석을 넣었다(시험 1파일, +8).
- `src/main` 차이 0이다. 운영 스케줄러, 네트워크 감시(NetworkIsolationGuard/Extension)와 귀속 단언, 외부 시도 허용 범위는 바꾸지 않았다.

## 원인 — 확정 범위

**확정(직접 재현):** 스케줄러를 켠 컨텍스트는 `TelegramTestIsolationTest$SchedulerProfile`(`@Nested`, `@ActiveProfiles("scheduler")` → 유효 프로필 test+scheduler)이다. `application-scheduler.yml`이 `app.scheduling.enabled=true`를 넣어 `SchedulerConfig.SchedulingEnabled`(`@ConditionalOnProperty`)가 켜진다. 이 클래스는 다음 세 조건을 모두 갖는다.

1. `@DirtiesContext`가 없어 클래스가 끝난 뒤에도 Spring 컨텍스트 캐시에 남는다. 예약 작업 30여 개가 JVM이 끝날 때까지 돈다.
2. `ExchangeHealthMonitor`가 진짜 빈이고 주소도 기본값 `https://api.upbit.com/v1/market/all`이다(루프백 대역 없음).
3. `checkHealth`가 `@Scheduled(fixedDelay=30000, initialDelay=10000)`이다.

그래서 이 컨텍스트가 시작되고 약 10초 뒤 `scheduler-*` 스레드가 api.upbit.com 이름 조회를 시도한다. 감시가 이를 막고, 그 순간 끝나는 클래스의 afterAll에 귀속시킨다.

**`app.scheduling.enabled=false`가 부족했던 이유:** 일반 시험 프로필(test)은 실제로 꺼져 있다. 하지만 이 중첩 클래스는 알림 설정만 보려고 scheduler 프로필을 **의도적으로** 켰다. 그러면서도 다른 scheduler 프로필 시험(SchedulerProfileCleanupTest)이 가진 수명 정리(`@DirtiesContext`)와 health 루프백(`LoopbackHealth`)을 갖지 않았다. 즉 프로필 누락이 아니라 **중첩 시험 컨텍스트의 수명 간섭**이다.

**전체 r2/r3 원문과의 대응(보존 test-results.zip의 XML 시각):**

| 회차 | SchedulerProfile 시작 | SqlTraceSelfTest 종료 | 비고 |
|---|---|---|---|
| r2 | 00:09:35 | 00:09:46.019 | 233개 중 마지막 클래스, `[scheduler-6]` |
| r3 | 02:27:00 | 02:27:10.019 | 233개 중 마지막 클래스, `[scheduler-7]` |

두 회차 모두 약 10초 간격(`initialDelay`)이다. SqlTraceSelfTest가 마지막 클래스였으므로 JVM이 곧 끝나 다음 주기(+40초)는 오지 않았고 차단은 1건뿐이었다. SqlTraceSelfTest 자체는 원인이 아니다. 귀속은 실행 시각에 따른 것이다.

**1144e00f Mock이 듣지 않은 이유:** SchedulerProfileCleanupTest는 이미 `@DirtiesContext(AFTER_CLASS)`와 `LoopbackHealth`(health 주소를 루프백 200으로 바꿈)로 격리돼 있었다. 따라서 이 클래스는 r2/r3 차단의 원인이 아니었고, Mock 추가는 결과를 바꾸지 못했다. 이 Mock은 해가 없어 후보에 그대로 두었다. 이 클래스가 유일 원인이라고 쓰지 않는다는 지시와 일치한다. 실제 원인은 다른 클래스다.

**추정(미확정):** 전체 회귀에서 클래스 순서가 바뀌어 SchedulerProfile 뒤에 40초 넘게 시험이 남으면, 차단이 여러 건 나오고 다른 클래스에 귀속될 수 있다. 보완 뒤에는 컨텍스트가 클래스 종료 때 닫히므로 이 경로도 함께 막힌다고 본다. 다만 전체 회귀로 확인하지 않았다. scheduler 프로필의 다른 예약 작업(뉴스·시세 동기화 등)이 이 클래스 안의 0.3초 동안 외부 연결을 시도하지 않는다는 것은 이번 조합에서 차단 0으로만 관측했다.

## 실행 기록 (모두 H2 메모리 시험 DB, `./gradlew :web-api:test --tests …`, 외부 서버·PG 0)

재현에는 커밋하지 않은 탐침 `ZzSchedulerLeakProbeTest`(스프링 없이 15초 대기, 원문은 이 폴더 사본, sha256 `5c4c6cc2…`)를 썼다. 앞 클래스의 남은 예약 작업이 연결을 시도하면 감시 확장이 탐침 클래스를 실패시킨다.

| 회차 | 소스 | 조합 | 결과 | NET-GUARD |
|---|---|---|---|---|
| runA | b6b2c4ed(보완 전) | Telegram + 탐침 | **rc1, 탐침 executionError FAILED** | 차단1 `resolve api.upbit.com [scheduler-7] ExchangeHealthMonitor.checkHealth:99`(r2/r3와 같은 원문) |
| runB | b6b2c4ed | 탐침 단독(대조) | rc0 | 차단0 |
| runC | 보완 작업본(`working-diff.patch`, 커밋 7f138a2b와 같은 내용) | Telegram + 탐침 | rc0 | 차단0. TG-ISOLATION test·test+scheduler 둘 다 실행·단언 통과 |
| runD | 같음 | Telegram + SchedulerProfileCleanupTest + SqlTraceSelfTest | rc0, 7건 실패0 | 차단0, 자기 인터페이스 6(루프백 health 등) |

같은 조합을 반복하지 않았다. 각 회차는 1회씩 실행했다. 작업본은 LF로 체크아웃했다(`core.autocrlf=false` worktree).

## 남은 한계

- 전체 회귀(1,915건)와 jar는 이번 범위가 아니므로 실행하지 않았다. r2/r3의 1실패가 이 보완으로 사라지는지는 전체 회귀 1회로만 확정된다.
- 탐침 방식은 클래스 실행 순서(Gradle 스캔 순서: service → zz)에 의존한다. runA/runC의 XML 시각에서 Telegram 다음에 탐침이 실행된 것을 확인했다.
- 운영 jar 기능 변경은 없다. 시험 파일만 바뀌었으므로 운영 이미지 7b936521에는 영향이 없다.
