# FD13 4차 — 프런트엔드 판단 근거·설정 출처·국면/차단/실행비용 카드 (2026-12-21)

상태: **로컬 구현·검증 제출(미배포, 미수용)**. 백엔드 근거: [FD13 3차](../fd13-decision-evidence-20261221/README.md).

## 변경
- `src/lib/types.ts`: `DecisionEvidence*` 타입(`DecisionEvidenceService` 레코드 1:1, BigDecimal→`number | null`, `Setting.value`→`unknown`).
- `src/lib/api.ts`: `fetchDecisionEvidence`(주입형 getter), `decisionEvidenceApi.get` / `getDecisionEvidence`. `PAPER #522..587`은 **요청 전에** `DecisionEvidenceProtectedError`; 응답 `sessionType/sessionId/windowDays` 불일치·`success=false`는 오류.
- `src/lib/decisionEvidence.ts`: 종류 매핑(DYNAMIC: REAL→`DYNAMIC`, PAPER→`DYN_PAPER`, 미확인→조회 안 함), 출처 라벨, `UNSET`→`—`, `NO_SAMPLES`/표본 0→`표본 없음`, 지연 null→`미계측`, `UNSPECIFIED`/`UNKNOWN` 분리.
- `src/components/DecisionEvidenceCard.tsx`: 접기/펼치기 지연 로드(펼치기 전 요청 0건), 7/30/90일·새로고침, 로딩/오류(`role=alert`, 0건 위장 금지)/빈 상태 분리, react-query 키(종류·번호·기간)+`AbortSignal`로 경합 방어, 출처 4종 배지 라이트/다크 고대비.
- 연결 화면: LIVE `/trading/[sessionId]`, DYNAMIC `/trading/dynamic/[id]`, PAPER `/paper-trading/[sessionId]` (각 `SessionEquityCurveCard` 바로 아래).
- `package.json`: `npm test` 스크립트 신설(`node --test` 기존 `tests/*.test.mjs`, `src/lib/*.test.mjs`).
- `tests/decisionEvidence.test.mjs` 7건.

## 검증 (로컬, Node v22.21.0)
- `npm test`: 198/198 통과(신규 7 포함; 보호 #522·#550·#587 호출 0건, #521·#588 허용).
- `npx tsc --noEmit`: 오류 0. `npm run build`(next build): 성공. 변경 파일 eslint: 문제 없음.

## 한계
- 실제 서버 응답·브라우저 렌더 미확인(운영/스테이징 미접속). BigDecimal 숫자 직렬화를 가정.
- 차단 사유 키는 정규화 코드 그대로 표시(한국어 라벨 미매핑). 컴포넌트 DOM 렌더 테스트 러너는 없어 소스 정적 검사로 연결을 확인.
