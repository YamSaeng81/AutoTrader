# 1월 백엔드 개선 3종 사전 준비 (2026-12-22, 격리 브랜치 — 메인 미병합)

브랜치 `YamSaeng81/january-backend-prep-20261222`, 베이스 `2aad85db`. push·SSH·배포·Flyway 파일 추가·`docker-compose.prod.yml` 변경 없음. 매매 판단·주문·손절·청산·보호 66세션 로직 변경 없음.

## 변경 파일
| 파일 | 내용 |
|---|---|
| `web-api/.../service/TelegramNotificationService.java` | `splitMessage(text,max)` 추가. `sendAttempt` 가 4,000자 초과일 때만 3,900자 이하·줄바꿈 우선·`(i/N)` 머리말 청크로 순차 전송. 4,000자 이하는 기존 경로(`sendSingleAttempt`, 본문 동일) |
| `web-api/.../dto/PerformanceSummaryResponse.java` | 선택 필드 `dynamicRealSessions`, `dynamicSummary`(+`DynamicSummary` DTO). 기존 필드 불변 |
| `web-api/.../service/DynamicPerformanceSummaryService.java` (신규) | dynamic_session REAL·비DELETED, position session_kind='DYNAMIC' 만 읽기 전용 집계. LIVE 와 같은 거래 기준(CLOSED+isTrade+closedSince) |
| `web-api/.../controller/TradingController.java` | `/performance` 응답에 위 선택 필드만 채움(LiveTradingService 무변경) |
| `web-api/src/test/.../TelegramMessageSplitTest.java`, `DynamicPerformanceSummaryTest.java` (신규) | 단위 테스트 |
| `docs/FD13_DRIFT_LATENCY_DESIGN_20261222.md` (신규) | latency_ms 계측 설계(V104 초안, 파일 미생성) |

## Gradle 결과 (로컬, --offline)
`gradlew.bat :web-api:test --offline --tests "*TelegramMessageSplitTest" --tests "*DynamicPerformanceSummaryTest" --tests "*Fd13*" --tests "*EngineBehaviorParityTest"` → BUILD SUCCESSFUL, **33건 통과·실패 0**
(TelegramMessageSplit 5, DynamicPerformanceSummary 4, Fd13DecisionEvidence 11, Fd13ExecutionDriftAndApi 8, EngineBehaviorParity 5).
추가 회귀 `--tests "*Telegram*" --tests "*TradingController*"` → BUILD SUCCESSFUL, 기존 Telegram 계열 전부 통과(재시도 12·MarkdownFallback 6·큐 포화 4 등).

## 알려진 한계
- 분할 전송 중 뒤 청크가 실패하면 `sendWithRetry` 재시도가 앞 청크를 다시 보내 중복 도착할 수 있다(4,000자 초과 재시도 유형 메시지에만 해당). 로그 행은 기존처럼 메시지당 1건.
- 분할 기준은 이스케이프 전 길이. MarkdownV2 이스케이프로 4,096자를 넘으면 기존 400→평문 재전송 경로를 탄다.
- DYNAMIC 요약은 세션당 포지션 쿼리 1회(N+1). REAL 세션 수가 적어 1월 범위에서는 허용, 늘면 IN 쿼리로 교체.
- DYNAMIC 세션별 리스크 지표(MDD·Sharpe 등)·청산 경로 분포는 넣지 않았다(null).

## 12/28 평가 후 메인 병합 체크리스트
- [ ] 평가 결과로 1월 적용 승인 확인(운영 실행 권한은 고정 출처 기준)
- [ ] 최신 main 으로 리베이스, 충돌 시 `TelegramNotificationService.sendAttempt`·`TradingController` 재확인
- [ ] 위 Gradle 명령 + `:web-api:test` 전체 재실행
- [ ] 프런트가 `dynamicRealSessions`/`dynamicSummary` 를 선택적으로 읽는지 확인(없어도 기존 화면 정상)
- [ ] FD13 latency: 승인 시 V104 번호 선점 여부 확인 후 설계서 §2~§6 대로 별도 커밋
- [ ] 배포는 별도 승인·런북 절차로

## 보강 커밋 (2026-12-22, 이전 커밋 `d70ca6ca` 위)
- `DynamicSessionRepository.findByTradingModeAndStatusNot` 추가 — 서비스가 `("REAL","DELETED")` 로 저장소에서 바로 거른다(findAll 제거). 테스트는 이 메서드를 목으로 두고 `findAll` 미호출을 검증.
- `splitMessage`: 상한을 `min(maxLength, 4096)` 으로 묶고 0 이하는 기본 3,900. `(i/N)\n` 머리말 길이를 청크 수가 안정될 때까지 다시 계산해 모든 청크가 상한 이하. 머리말을 못 담는 극소 상한은 머리말 없이 자른다. 테스트 추가: maxLength=5000, 1,000개 넘는 청크(max=20), 0·음수 상한.
- Gradle(`--offline`, 지정 4종 + `*Telegram*`): BUILD SUCCESSFUL, 90건 통과·실패 0 (지정 4종 36건: Split 8, DynamicSummary 4, Fd13 19, Parity 5).
- 이 보강 커밋 SHA는 커밋 후 `git log -1` 로 확인한다(자기 SHA는 커밋 안에 적을 수 없음).
