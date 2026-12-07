# Claude 독립 검토 — 평가 원장 r3 a409c32d

지시: [CLAUDE_NEXT](../evaluation-attempt-r3-20261207/CLAUDE_NEXT.md). 대상: `candidate/evaluation-attempt-bf2514f5a`의 a409c32d. 3830c030 대비 바뀐 4파일(원장, V97, 기존 시험, PG 시험)과 bf2514f5a의 캔들 원천 소스만 읽었다.

하지 않은 것:
- 제품 수정
- 운영 접속(DB·임대·세션·주문·배포)
- 기존 15시험·PG 시험·전체 회귀·jar 빌드의 반복

Codex 엔진 파일은 편집하지 않았다.

**수용 범위:** 엔진에 연결되지 않은 부품이다. 이 검토를 재평가 결함이 해결됐다는 근거로 쓰지 않는다.

## 실행 — [EvaluationAttemptLedgerR3ReviewTest](EvaluationAttemptLedgerR3ReviewTest.java), 3/3 통과, 실패·건너뜀 0

- `git archive a409c32d` → `D:/tmp/eval-a409`에 시험 파일 1개를 추가하고 `gradlew --offline :web-api:test --tests '*EvaluationAttemptLedgerR3ReviewTest'`를 1회 실행했다.
- 원문: [XML](review-tests.xml), [콘솔](review-console.txt). 외부 접속 시도는 0건이다([요약](NET-GUARD-summary.txt)).
- 결과는 **H2뿐이며 PG로 넓히지 않는다.** 각 시험은 현재 동작을 단언하므로, 통과는 그 동작이 실제로 있다는 뜻이다.

| # | 실제 관측 (H2, DYNAMIC 94, H1) | 판단 |
|---|---|---|
| C1 | 봉 T의 **끝 시각**(T+1h)으로 한 번 청구하면 성공한다. 이어서 진짜 다음 봉 T+1h와 진짜 이번 봉 T는 **둘 다 false**다. | 시작과 끝을 섞으면 중복은 생기지 않지만 **봉 1개를 잃는다**. 정각 검사만으로는 막지 못한다(Codex README와 같은 결론을 숫자로 확인). |
| C2 | 하루 뒤 정각 봉을 청구하면 성공한다. 그 뒤 +1h, +23h 실제 봉은 **false**다. | **새 경계.** 미래 쪽 상한이 없다. 시각이 한 번 잘못 들어오면(시계 오차, 끝 시각, 잘못된 원천) cursor가 앞으로 뛰고, 그 시각까지 그 흐름의 진입 평가가 모두 막힌다. 판정은 닫힘 쪽이지만, 진입이 계속 막히는 것도 결함이다. |
| C3 | cursor 행 없이 attempt 행만 있으면 그 봉은 매번 `IllegalStateException("…inconsistent")`가 나고 cursor는 0행이다. 다음 봉은 true다. | 실패가 닫힘 쪽이고 그 봉에 국한된다. 정상 경로에서는 두 행이 한 트랜잭션에 쓰이므로 이 상태는 수동 삭제나 이전 스키마가 남은 경우에만 생긴다. 매 틱 예외가 나므로 엔진이 이 예외를 보호 경로와 분리해야 한다(연결판 몫). |

## 1. r2가 R1·R2·지문 변경 재청구를 막는가 (코드와 보존 근거)

- **R1(지문 표기 두 가지) — 닫힘.**
  - `Key`는 `[a-f0-9]{12}`만 받고, V97에 `CHECK (char_length(ruleset_hash)=12)`가 있다. 기존 시험 `onlyCanonicalFingerprintIsAccepted`가 64자 지문을 거절한다.
  - 지문은 이제 기본키에서도 빠졌다.
  - 제품 원천 `RulesetFingerprint.sha256Prefix`는 `Character.forDigit`로 소문자 hex를 만든다(bf2514f5a 원문). 따라서 형식이 맞는다.
- **R2(모드 이름공간) — 닫힘.**
  - 모드는 기본키와 cursor에서 빠졌다.
  - `Key`가 LIVE+PAPER, PAPER+REAL 조합을 거절하고, V97 CHECK 2개가 같은 제약을 둔다.
  - `verifyOwner`가 세션 행의 모드와 호출자가 넘긴 모드를 대조한다. LIVE는 REAL, PAPER는 PAPER로 고정된다.
- **같은 실행 안의 지문 변경 재청구 — 닫힘.** 기존 시험 `changedFingerprintDoesNotRestoreTheSameRunBar`가 근거다.
- **남은 점(추론):** 실행 시작 시각(`runStartedAt`)은 여전히 기본키와 cursor 키에 들어 있다.
  - bf2514f5a의 DYNAMIC 시작은 `session.setStartedAt(Instant.now())`(`DynamicTradingService:678`)이다.
  - 따라서 정지 후 다시 시작하면 새 cursor가 생기고, 같은 봉을 다시 청구할 수 있다.
  - 기존 시험 `independentRunsMarketsAndCandlesRemainIndependent`가 이를 '독립'으로 의도한 동작이라고 단언한다.
  - 이 동작을 허용할지는 계약 결정점으로 남긴다.

## 2. r3 cursor 검토

- **시각이 다른 동시 요청(추론, 시험하지 않음).**
  - 같은 흐름의 요청은 cursor 생성(`ON CONFLICT DO NOTHING`)과 `SELECT … FOR UPDATE`에서 직렬화된다.
  - 나중 봉이 먼저 커밋되면 이전 봉은 false가 된다(단조). 이전 봉이 먼저면 둘 다 true다. 즉 결과가 도착 순서에 달려 있지만, 중복은 생기지 않는다.
  - PG READ COMMITTED에서 cursor를 동시에 처음 삽입할 때 두 번째 요청은 첫 번째의 커밋을 기다린다. 이는 PG의 일반 동작에 근거한 추론이며 실행하지 않았다.
  - 시각이 다른 동시 요청은 숫자로 재현하지 않았다. 동일 키 8경쟁은 지시대로 늘리지 않았다.
- **cursor와 attempt의 불일치.**
  - attempt만 있는 경우: C3에서 재현했다. 닫힘이고 그 봉에 국한된다.
  - cursor만 앞서 있는 경우(attempt 삭제): 이전 봉이 false다. 코드상 명백하므로 시험하지 않았다.
  - 확인 필요: V97 파일이 3830c030 이후 **같은 버전 번호로 내용만 바뀌었다**. 어디에도 적용된 적이 없어야 Flyway 체크섬 충돌이 없다. 운영과 로컬 DB에 적용 이력이 없는지는 확인하지 않았다.
- **실패 후 소비(추론).**
  - 청구와 cursor 전진은 독립 커밋이므로, 그 뒤 호출자가 실패하거나 프로세스가 죽어도 그 봉은 소비된 상태다.
  - 더불어 이제는 **그보다 이전의 미기록 봉도 모두 막힌다**(cursor). 3830c030보다 소비 범위가 넓어졌다.
  - '처리 중 사망한 BUY 봉'은 A3 결정점 그대로 남는다.
- **식별자 범위.**
  - cursor 키는 엔진·세션·실행 시작·마켓·주기다. 모드와 지문은 키에 넣지 않았고, 기본키와도 일관된다.
  - 주기가 다르면 독립된 흐름이다. 같은 세션이 주기를 바꾸는 경우는 미검증이다.
  - `verifyOwner`는 잠금 없이 `RUNNING`과 시작 시각을 읽는다. 확인 직후 정지 또는 재시작이 겹치는 경합은 Codex가 미해결로 적은 그대로다.
  - LIVE와 PAPER 세션의 `status` 값에 `RUNNING` 외의 평가 상태가 있는지는 미검증이다. PAPER `VirtualBalanceEntity`는 주석상 `RUNNING|STOPPED`만 있다.

## 3. 캔들 시각 계약 (bf2514f5a 로컬 소스만 읽음)

- **원천.**
  - `UpbitCandleCollector.parseCandleTime`이 Upbit `candle_date_time_utc`를 UTC Instant로 읽는다.
  - `Candle.time`은 이 값 그대로이고, Upbit 의미상 **봉 시작 시각**이다.
  - 캐시 `market_data_cache.time`은 `TIMESTAMPTZ`이고 엔티티는 `Instant`이므로 시간대 변환은 없다.
  - REST가 실패하면 캐시 값을 그대로 쓴다.
- **닫힌 봉 선택.**
  - DYNAMIC `closedCandleSlice`, LIVE(1233행 부근), PAPER(924행 부근)가 같은 식을 쓴다: 마지막 봉의 `time + 주기 <= now`이면 닫힌 봉, 아니면 직전 봉.
  - 평가 키는 `evalCandles` 마지막 원소의 `getTime()`, 즉 **시작 시각**이다. 원장의 '봉 시작 정각' 규칙과 일치한다.
  - 예외: 봉이 2개 미만이면 형성 중인 봉을 그대로 반환한다. 이 경우에도 시작 시각이므로 정각 검사는 통과한다.
- **7개 주기.**
  - 수집기는 M1~H4를 `minutes`(1/5/15/30/60/240)로, D1을 `days`로 받는다. `TimeframeUtils`와 원장의 7개 주기와 같다.
  - `TimeframeUtils`는 모르는 주기를 60분으로 바꾸지만 원장은 예외를 낸다. 이 차이는 닫힘 쪽이다.
- **미확인 → 결정점.**
  - Upbit H4(240분) 봉과 D1 봉의 시작 시각이 실제로 UTC `floorMod(epoch, 14400/86400)=0`에 맞는지는 로컬 소스로 확인할 수 없다(거래소 규칙).
  - 맞지 않으면 그 주기는 **모든 청구가 예외**로 끝나 진입이 상시 막힌다.
  - 실제 캐시 표본으로 확인하기 전까지 H4·D1은 결정점이다. M1~H1은 UTC 정각과 KST 정각이 같으므로 문제가 없다.
- **혼용 방지에 대해:** 정각 검사로는 시작과 끝의 혼용을 막지 못한다(C1). 현재 세 엔진은 모두 시작 시각을 넘기지만, 이는 연결판이 지켜야 할 호출 계약이지 원장이 강제하는 것이 아니다.

## 최소 제안 (구현하지 않음)

1. 청구 시각에 상한을 둔다: `closedCandleTime + 주기 <= 판정 시계`가 아니면 거절한다(C1·C2를 함께 막는다). 시계 원천은 엔진의 `EntryClock`과 같게 한다.
2. 연결판 시험에 "원장 예외(C3 포함)가 나도 보호 매도와 기존 의도 복구는 진행된다"를 넣는다.
3. H4·D1 실제 캐시 표본의 시각 경계를 1회 읽어 확인한다(읽기 승인이 있을 때). 그 전에는 두 주기를 연결 대상에서 빼거나 결정점으로 둔다.
4. 재시작 뒤 새 실행에서 같은 봉을 허용할지 계약으로 적는다. V97은 버전 번호를 고정하기 전에 적용 이력이 없는지 확인한다.

새로 찾은 경계는 C2(미래 상한 없음) 하나다. C1과 C3은 이미 알려진 추론을 숫자로 확인한 것이다. 체크섬은 [SHA256SUMS](SHA256SUMS)에 있다.
