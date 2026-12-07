# Claude 독립 검토 §1 — 709cfd4d 평가 게이트

대상: 후보 `709cfd4d`(origin/candidate/evaluation-attempt-bf2514f5a)의 `EvaluationAttemptGate`와 세 엔진 호출부. 운영 호출0, 제품 수정0. 별도 작업 사본(d:/tmp)에서 새 시험 1건만 실행했다(H2·PG 없이 단위 시험). 기존 40건·PG20·전체 회귀는 다시 돌리지 않았다.

## 새 반례 (재현)
`ClaudeGateContentionTest.healthyDatabaseStillRejectsThirdConcurrentEngine`: 결과 tests=1 failures=0, 반례 재현(`TEST-…xml`, `build.txt`).
DB가 정상(200ms, 500ms 예산 안)이어도 3개 호출이 동시에 들어오면 2개만 CLAIMED, 1개는 `WORKERS_BUSY`→UNCONFIRMED.
- 근거(코드 추론): 게이트는 싱글턴이고 작업자 2개·대기열 0·AbortPolicy다. LIVE·DYNAMIC·PAPER 정기 실행은 `SchedulerConfig` 풀 8개에서 동시에 돈다.
- 영향(추론): 그 봉 전략 평가가 이번 회차를 건너뛴다. 원장에 소비가 남지 않아 다음 회차(≤60초)에 재시도하므로 기회 상실이 아닌 지연이다. 다만 경고 로그와 DYNAMIC `평가원장차단` 수에 DB 이상이 없어도 잡힌다. 그래서 이 칸만으로 DB 결함을 판정할 수 없다.
- 제안(Codex): 짧은 대기열 허용 또는 엔진별 작업자, 아니면 `WORKERS_BUSY`를 결함 계수와 분리.

## 반례 없음 (확인)
- 보호 청산: DYNAMIC 보유 경로는 손절·익절·시간 청산 뒤에 게이트를 부른다(1629행). LIVE(1255)와 PAPER(941)는 신호만 HOLD로 바꾸고 아래 보호 감시를 계속한다. 실패한 판정이 보호 매도를 막는 경로는 찾지 못했다(코드 추론, 기존 ProtectionTest가 재현을 맡음).
- 늦은 DB 완료: 취소 뒤 커밋이 일어나면 그 봉을 잃는다. 이는 r4 README에서 보수적 정책으로 이미 받아들였다. 작업자 안에 매매 콜백은 없다.
- 활성 봉: 원장 `requireClosed`가 판정 시계로 미마감·미래 봉을 거절한다(53a2f6f8). 게이트의 activate 경계는 기존 시험과 겹친다.
- 포화(느린 DB): 기존 `saturatedWorkersRejectWithoutQueuing`과 겹친다. 연결 시간 제한은 5초다.
