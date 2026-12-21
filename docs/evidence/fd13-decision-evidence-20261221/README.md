# FD13 3차 — 판단 근거·설정 출처·국면/차단/실행비용 통합 요약 읽기 API (2026-12-21)

상태: 로컬 구현·시험 통과(운영 배포·SSH 없음). Flyway 추가 0, 매매 판단/실행 로직 변경 0, DB 쓰기 0.

## API 계약

`GET /api/v1/logs/decision-evidence?sessionType=&sessionId=&days=30`

| 조건 | 응답 |
|---|---|
| `sessionType=PAPER` 이고 `522 <= sessionId <= 587` | 403 (`SessionDeletionGuard.isProtectedPaper`, 저장소 조회 0건) |
| sessionType 이 LIVE/DYNAMIC/DYN_PAPER/PAPER 아님(대소문자 무시), sessionId ≤ 0, days ∉ [1,90] | 400 |
| 세션 없음, DYNAMIC↔DYN_PAPER 모드 불일치(`dynamic_session.trading_mode`) | 404 |

응답 `ApiResponse.data`:

- `session`: sessionType, sessionId, strategyName, coinPair(동적은 currentCoinPair), timeframe, status, windowDays, fromUtc, toUtc
- `effectiveSettings[]`: `{ key, value, source }`
- `decisions`: totalEvaluations, signalCounts{BUY,SELL,HOLD,OTHER}, executedCount, blockedCount, blockedReasons[{key,count}] 상위 10(`BlockedReasonNormalizer`), regimeDistribution(공란→`UNSPECIFIED`), rulesetHashes(공란→`UNKNOWN`)
- `executionDrift`: status(`OK`|`NO_SAMPLES`), sampleCount, avgSlippageBps, maxAbsSlippageBps, avgLatencyMs

조회 원천: 세션 테이블(`live_trading_session`/`dynamic_session`/`paper_trading.virtual_balance`), `risk_config` 최신 행, `strategy_log`(session_type·session_id·created_at ≥ from), `execution_drift_log`(session_kind·session_id·executed_at ≥ from). 저장소에는 읽기 전용 파생 조회 2개만 추가했다.

## 설정 출처 규칙

| 키 | 규칙 |
|---|---|
| `strategyParams.*` (필터·VT 키 제외) | 세션 값 → SESSION_OVERRIDE, 없으면 `strategyParams` 한 줄 UNSET |
| stopLossPct | 세션 → SESSION_OVERRIDE, 없으면 risk_config.stop_loss_pct → GLOBAL_DB, 없으면 UNSET |
| investRatio | 세션 → SESSION_OVERRIDE, 없으면 risk_config.invest_ratio_pct → GLOBAL_DB, 없으면 UNSET |
| maxHoldHours | 세션 → SESSION_OVERRIDE, 없으면 24 CODE_DEFAULT |
| `entryFilter.*`, `volTarget.targetDailyVolPct` | 세션 → SESSION_OVERRIDE, 없으면 UNSET(null=꺼짐 규약) |
| `volTarget.minScale` | 세션 → SESSION_OVERRIDE; VT 켜짐이면 0.25 CODE_DEFAULT; 아니면 UNSET |
| `dynamic.minAtrPct/maxSpreadPct/maxCandidateSize` (동적만) | 세션 → SESSION_OVERRIDE, 없으면 risk_config.scan_* → GLOBAL_DB, 없으면 UNSET |
| `dynamic.targetWatchSize/watchlistRefreshMin` | 세션 또는 UNSET |
| `global.*` (손실 한도·maxPositions·cooldown·회로 차단 등, 동적은 scan_* 추가) | risk_config 값 → GLOBAL_DB, null/행 없음 → UNSET |

미설정 값은 0 으로 채우지 않고 `value=null, source=UNSET` 이다.

## 시험

`./gradlew :web-api:test --tests "*Fd13DecisionEvidenceTest*" --tests "*Fd13ExecutionDriftAndApiTest*" --offline` → BUILD SUCCESSFUL. Fd13DecisionEvidenceTest 11/11, Fd13ExecutionDriftAndApiTest 8/8 (실패·건너뜀 0).

검증 내용: PAPER #522·#587 403 + 저장소 상호작용 0 / #521·#588 허용, 네 가지 출처 분류, BUY/SELL/HOLD/OTHER·wasExecuted·차단 정규화·국면 UNSPECIFIED·해시 UNKNOWN, 드리프트 0건 null+NO_SAMPLES·N건 평균/최대 bps, MockMvc 403/400/404/200.

## 한계

- `execution_drift_log` 에 지연 컬럼이 없어 `avgLatencyMs` 는 항상 null 이다.
- bps = `slippage_pct × 100`. 슬리피지 null 행은 표본에서 제외한다.
- 엔티티 `@PrePersist` 가 maxHoldHours 를 채우므로 저장된 세션은 사실상 SESSION_OVERRIDE 로 보인다(사용자 지정과 기본 채움을 구분할 열이 없음).
- 코드 기본값은 문서로 확정된 값(maxHoldHours 24, VT minScale 0.25)만 표기한다. 엔진 내부 하드코딩 폴백은 다루지 않는다.
- 시험은 저장소 모의(H2 미사용)다. 운영 DB 대조는 하지 않았다.
