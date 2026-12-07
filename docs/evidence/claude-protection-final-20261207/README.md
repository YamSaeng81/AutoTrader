# Claude 독립 검토 — 최종 보호 통합판 5ba31072

지시: [CLAUDE_NEXT](../protection-final-20261207/CLAUDE_NEXT.md). 대상 `5ba31072`(부모 `14c8d600`). 운영 호출 0, 제품 수정 0. Codex 작업 사본은 건드리지 않았고 `git archive`로 만든 `d:/tmp/claude-pf-{5ba31072,14c8d600}`에서 새 시험 1클래스만 실행했다(H2). 기존 80개·전체 회귀·jar는 다시 돌리지 않았다.

## §1 보호 매도 — 새 시험 3건 (실제 실행)

| 시험 | 5ba | 14c 대조 | 판정 |
|---|---|---|---|
| PF1 닫힌 포지션에 남은 UNKNOWN SELL + 같은 LIVE 세션 새 OPEN 손절 | **실패**: OPEN 유지, 매도 0, 로그 없음 | 통과(CLOSING) — 그러나 `중복 주문 거부`, 매도 0 | 기존 결함 + 5ba에서 무경고화 |
| PF2 afterCommit 콜백 안에서 발행(DYNAMIC PAPER 매수 형식) | 통과 g0=0→g1=1, 즉시 점검 | 해당 없음 | 반례 없음 |
| PF3 롤백 트랜잭션 안 발행(LIVE·DYNAMIC) | 통과 g 불변, 간격 유지 | 해당 없음 | 반례 없음 |

원문: `TEST-ClaudeProtectionFinalTest-*.xml`, `build-*.txt`, 시험 소스 `ClaudeProtectionFinalTest-*.java.txt`.

### PF1 상세 (결함, 제품 수정 안 함)
- 재현: LIVE 세션 S·코인 C에 OPEN 포지션(평균 300·손절가 285)과, 이미 CLOSED인 다른 포지션의 SELL 주문(state=UNKNOWN). 시세 280을 실시간 처리기에 넣는다.
- 기대: 손절 발동 → 매도 의도 생성(CLOSING).
- 실제 5ba: `sellIntentPending`(LiveTradingService 3556~3579행)이 세션+코인 단위로 활성 SELL을 보고 매도하지 않는다. 경고 로그 없이 보호선만 다시 넣고, `recordSlCheck`는 점검으로 기록된다.
- 실제 14c: `실시간 손절 발동` 경고 뒤 OrderExecutionEngine 687~690행의 세션+코인+side 활성 중복 거부로 의도가 없다. 포지션은 주문 없는 CLOSING이고 정산 루프(“SELL 주문 없음 — OPEN 롤백”)가 되돌린다. 매도는 일어나지 않는다.
- 원인: 활성 SELL 판정 범위가 포지션이 아니라 세션+코인이다. UNKNOWN은 V91 수동 조정 뒤에도 상태가 UNKNOWN으로 남고(OrderExecutionEngine 1152행), CLOSING 타임아웃 롤백(LiveTradingService 2971~2983행)은 활성 주문을 남긴 채 OPEN으로 돌린다. LIVE 세션은 코인이 하나라서, 그 주문이 남아 있는 동안 해당 세션의 실시간 손절 매도가 모두 막힌다.
- 영향: 매도 차단은 14c부터 있던 결함이다(회귀 아님). 5ba에서는 경고 로그와 CLOSING↔OPEN 반복도 사라져 운영자가 알아챌 신호가 줄었다. 폴링 손절 경로(1365·1380·1414·1507행)도 같은 엔진 거부를 지나므로 대체 경로가 아니다(코드 검토, 실행 안 함).
- 제안(Codex 판단): 활성 SELL 판정을 같은 포지션 주문으로 좁히거나, 닫힌 포지션·조정 완료 UNKNOWN을 제외한다. 적어도 손절 발동 + 보류 시에는 경고 로그와 알림을 남긴다. 독립 후보로 다루고 자동 병합하지 않는다.

### 코드 검토만 (새로 실행 안 함)
- 발행→수신 연결: OrderSettlementService 365행은 트랜잭션 안에서 바로 발행하므로 AFTER_COMMIT 리스너가 커밋 뒤 실행되고, 롤백되면 실행되지 않는다(PF3와 같은 방식). OrderExecutionEngine `publishPositionExposureAfterCommit`과 DYNAMIC PAPER `runAfterCommit` 발행은 PF2 방식(afterCommit 안 발행 → afterCompletion에서 리스너 실행)이다.
- generation 경합: 점검 시작 때 generation을 읽고, 바뀌면 `firstHit`=true, `store` 거절 → 간격 표지를 삭제한다. 모든 순서에서 다음 시세가 전체 점검을 하게 된다. 보호선을 잃거나 오래된 보호선을 다시 쓰는 순서는 찾지 못했다. 기존 `staleScanCannotOverwrite…`와 같은 범위다.
- throttle 초기화: LIVE는 주문 없음·FAILED/CANCELLED·부분 매도 OPEN 복귀만 `runAfterCommit`로 처리하고, 타임아웃 롤백은 하지 않는다. DYNAMIC은 타임아웃이 `false`이고 나머지가 `true`다. `reattachRolledBackPosition`에서 세션 없음·비실행으로 일찍 끝나는 경로는 초기화하지 않지만 감시 대상도 아니다.
- 찾지 못한 범위: DYNAMIC의 같은 세션+코인 활성 주문 차단(PF1의 DYNAMIC판), 평가 원장 DB 실패와 보호 매도의 결합(이전 게이트 검토의 코드 추론 이상은 하지 않음), PG 실제 잠금. 모든 보호 청산이 검증됐다고 넓히지 않는다.

## §2 12칸 신뢰 표 — 5ba31072 연결 준비

- 비교(git show): 14c와 5ba의 DynamicTradingService 1~2050행이 바이트 단위로 같다(md5 `cf25835d…`). SCANNING 줄은 1371~1375행이고, `attemptBlocked` 선언은 1086행, 누적은 1162행(`evaluationDecision(...).permits()` 거절)이다. EvaluationAttemptGate 파일도 같다. 14c..5ba 차이는 2055행 이후 보호 경로뿐이다.
- 새 사본: `segments_checked_v3.py`, `read12.py`에 전체 SHA `5ba31072ed7602be573338ba9ba3691fb3ca55c7` 한 줄씩만 추가했다(기존 SHA·접두사 규칙 불변). 원본 `claude-scan12-integration-20261207/`은 수정하지 않았다.
- 검증: `test_5ba_sha.txt`(새 4건 OK: 새 SHA 선택, 접두사·대문자·1자 변경·공백·초과 길이 거절, 기존 3계약 칸 수 불변). `test_scan12_integration.txt`(기존 연결 시험 사본 16건 OK, 11칸 bf25 출력 포함). 사본은 실행기 경로만 이 폴더로 바꿨다. 처음 실행은 원본 경로를 가리켜 1건 실패했고, 경로를 고친 뒤 통과했다.
- 실제 운영 12칸 검증이 아니다. 제품 SHA가 바뀌면 이 표는 자동 적용되지 않는다. 최종 값은 Codex가 고정한다.

체크섬: `SHA256SUMS`.
