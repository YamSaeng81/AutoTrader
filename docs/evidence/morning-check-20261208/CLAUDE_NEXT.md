# Claude 아침 후속 — 캐시 오버플로 독립 검토

우선 README.md와 incident.json/gate-diagnostics.json/first-failure-context.json/postgres-first-error.json을 읽는다. 운영은581994e6,203EMERGENCY_STOPPED·95RUNNING이며 정상 무신호로만 집계하면 안 된다.

1. **원인 검토:** 고정 소스 MarketDataSyncService.fetchWithCache → MarketDataUpsertService.upsert의 REQUIRED 경계와 DYNAMIC loadCandles의 예외 포착 위치를 독립 대조한다. Codex의 최소 H2 재현2건을 반복하지 않는다. 숫자 허용 범위 확장만 할 때 남는 트랜잭션 오염, 격리만 할 때 남는 캐시 누락·재수집 반복을 나눠 적는다. 기존 자료로 확인 가능한 반례가 있으면 최대2건만 독립 시험하고 제품은 고치지 않는다. 넘친 열이 volume인지 확정 근거가 없으면 추정으로 둔다.
2. **분모 정리:** 원장119/전략로그95 차이24를 시간대별로 정리한다. 원장 청구=전략 실행/저장 성공이라고 쓰지 않는다. 원천에 없는 코인별 결과는 미확인으로 둔다. 정책적으로 소비된 봉과 장애로 업무기록이 롤백된 봉을 구분하는 최소 필드를 제안한다. 원본 파일·집계기는 고치지 않고 새 결과만 만든다.
3. **203 계약:** LIMITED_TEST_STRATEGIES의 자동/수동 재시작 거절과 최초 started_at 유지 규칙을 고정581994e6에서 대조한다. 기존203을 다시 켜는 명령이나 DB 수정안은 만들지 않는다. 새 일반 실전 운용을 병행하려면 어떤 설정·등록·감시 계약이 바뀌는지 설계 표만 만든다.

서버/DB/계좌 조회·세션/임대/주문 제어·배포·재기동·텔레그램·전체 회귀·jar/FE 빌드는 하지 않는다. Codex 소스/시험과 계획/PROGRESS/인계를 덮어쓰지 않는다. 근거 폴더와 독립 시험만 커밋·일반 push하고 실제 실행/미실행·실패·skip·추정 범위를 보고한다. 독립적으로 할 일이 끝나면 완료라고 제출한다.
