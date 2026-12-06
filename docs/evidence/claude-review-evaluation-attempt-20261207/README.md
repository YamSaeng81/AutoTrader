# Claude 독립 검토 — 평가 시도 원장 부품 3830c030

지시: [CLAUDE_REVIEW_REQUEST](../evaluation-attempt-core-20261207/CLAUDE_REVIEW_REQUEST.md). 대상은 `EvaluationAttemptLedger`·`V97`·`EvaluationAttemptLedgerTest` 3파일뿐이다. 제품 수정 0. 운영 접속·DB·주문·배포 0. A3·새 JVM 시험·전체 회귀·jar 빌드 반복 0. Codex 진행 파일(엔진 호출·보호 매도·최초 활성화·단조 시각)은 열어 보기만 했고 편집하지 않았다.

**수용 범위:** 엔진에 연결되지 않은 부품이다. 이 검토는 재평가 결함이 해결됐다는 근거가 아니다.

## 실행 — [EvaluationAttemptLedgerReviewTest](EvaluationAttemptLedgerReviewTest.java) 4/4, 실패·skip 0

- 실행 위치: `git archive 3830c030` → `D:/tmp/eval-3830`에 시험 파일 1개만 추가. `gradlew --offline :web-api:test --tests '*EvaluationAttemptLedgerReviewTest'` 1회 실행.
- 결과: [XML](review-tests.xml), [콘솔](review-console.txt). 네트워크 격리 요약상 외부 시도 0건([요약](NET-GUARD-summary.txt)).
- **모두 H2(PostgreSQL 모드) 결과다. PG로 확대하지 않는다.** 각 시험은 현재 동작을 단언한다. 따라서 '통과'는 아래 동작이 실제로 있다는 뜻이다.

| # | 검토 축 | 실제 관측 (H2) | 판단 |
|---|---|---|---|
| R1 | 키 식별 충돌 | 같은 세션·봉에서 지문 `123456abcdef`(12자)와, 같은 접두에 52자를 더한 64자 지문이 **둘 다 true** | **반례.** 제품 `RulesetRegistry`·`ruleset_hash` 열(길이 16)은 12자다. 그런데 Key는 64자도 받는다. 호출부 하나가 다른 표기를 쓰면 같은 봉을 두 번 청구할 수 있다 |
| R2 | 이름공간·모드 | 같은 세션 94의 DYNAMIC/REAL과 DYNAMIC/PAPER가 **둘 다 true**. LIVE/PAPER 조합도 거절하지 않음 | **반례(약).** 모드는 세션의 속성인데 호출자가 따로 넘긴다. 잘못 넘기면 두 번째 이름공간이 생긴다. PAPER 엔진만 모드를 검사한다 |
| R3 | DB 오류·연결 풀 | 풀 1개를 바깥 트랜잭션이 쥔 상태에서 `tryClaim` → 1014ms 대기 후 `CannotCreateTransactionException`. 행 0 | 반례 아님. 실패는 닫힘 쪽(허가 아님)이다. 다만 대기 상한은 `setTimeout(5)`가 아니라 **풀의 connectionTimeout**이 정한다(운영 Hikari 기본 30초). 엔진 틱이 이 예외를 어떻게 처리하는지는 연결판 몫이다 |
| R4 | 시각·정밀도 | JVM 기본 시간대를 UTC → Asia/Seoul로 바꾸고 다시 청구 → false | 반례 없음(H2). 같은 순간이면 같은 키다. PG 드라이버 동작은 미검증 |

## 추론만 한 것 (실행하지 않음)

- **외부 rollback:** 기존 시험 `callerRollbackDoesNotRestoreClaim`과 같은 축이라 추가하지 않았다. 원문상 REQUIRES_NEW 커밋이므로 바깥이 롤백되거나 프로세스가 죽어도 청구는 남는다. 따라서 청구 뒤 평가 전에 실패하면 그 봉은 다시 평가되지 않는다. 이것은 A3에서 '처리 중 사망한 BUY 봉' 결정점으로 이미 열려 있는 문제이고, 부품 결함은 아니다.
- **동시 청구:** 기존 8스레드 시험과 Codex의 PG 8연결 SQL 시험으로 충분하다고 보고 추가하지 않았다. 다만 Java 트랜잭션 실행기와 실제 PG 풀을 묶은 검증은 아직 없다(README의 말과 같다).
- **키에 runStartedAt·rulesetHash가 들어간 것의 의미:**
  - 세션을 일시정지했다가 재개하거나, 규칙 지문이 바뀌면 같은 봉을 다시 청구할 수 있다.
  - bf2514f5a `RulesetRegistry.leaseRule`은 임대 설정이 `REQUIRED`일 때와 `CONFIG_INVALID`(모든 실자금 매수 거절)일 때 지문을 다르게 만든다. 그래서 '설정 무효 때문에 거절 → 설정 수리 → 지문 변경 → 같은 봉 재청구'가 가능하다. 이는 월요일 G 반례(임시 관문 거절 뒤 재평가)와 같은 모양이다.
  - 부품 단독으로는 결함이 아니다. 엔진 연결 때 지문 원천과 그 의미를 정해야 한다(Codex README 3번).
- `closedCandleTime`이 봉 경계(시작/끝)인지 Key가 검사하지 않는다. 호출부가 '시작 시각'과 '종료 시각'을 섞으면 같은 봉이 두 키가 된다.
- 단조성 없음: UNIQUE만으로는 '이미 지난 봉, 그런데 기록이 없는 봉'으로 돌아가는 것을 막지 못한다. Codex README 3번이 이미 지적했다.

## 최소 제안 (구현하지 않음)

1. Key의 지문 형식을 제품 형식 하나(12자 소문자 hex)로 좁힌다. 또는 64자를 받을 때 12자로 정규화한다(R1).
2. 모드를 호출자 입력에서 빼고 세션 행에서 유도한다. 아니면 최소한 LIVE/PAPER처럼 없는 조합을 거절한다(R2).
3. 청구 실패(연결 획득 실패 포함)의 대기 상한을 엔진 틱 주기 안으로 명시한다. 이 예외가 보호 매도 경로까지 막지 않도록 연결판 시험에 넣는다(R3, Codex 2번과 연결).
4. 연결판에서 지문 변경·재개(새 runStartedAt) 때의 같은 봉 재청구를 허용할지 계약으로 적는다.

## 기록

- 검토 시각: 12-07, 대상 커밋 3830c030 고정. 후속 커밋은 보지 않았다.
- 공용 관리 문서는 고치지 않았다. 체크섬은 [SHA256SUMS](SHA256SUMS)에 있다.
