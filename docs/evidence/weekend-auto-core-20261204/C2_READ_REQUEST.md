# C2 보호 경로 — 별도 관측 요청 초안

상태: 준비만 됨. Codex 개발 세션에서는 서버/DB/거래소를 읽거나 호출하지 않았다. 실행은 별도 승인된 관측 배치만 담당한다.

## 고정 범위

- 제품 소스 핀: `bf2514f5a6cf79196c5ad65de667baf5ebd27497`
- 감시 핀: `c9cf1cfe` (관측 측이 실제 배포 참조와 일치하는지 먼저 확인)
- 대상: `#203`, `#94`의 기존 보존 로그/자료. 관측 시각과 boot/image를 함께 기록한다.
- 새 세션·주문·임대·REST 강제 조회를 만들지 않는다. 현재 확인된/보존된 자료만 읽고, 자료가 없으면 `미수집`으로 남긴다.

## 필요한 이벤트 묶음

1. **WS/REST 보완 실패·복구**: WS 상태/복구 시각, fallback 활성·비활성, 코인별 REST 요청 결과와 가격 시각, 이벤트 발행/처리 결과, 실제 `lastSlCheckAt` 전후값.
2. **새 포지션 보호선**: 포지션 생성/부분체결 시각과 식별자, 코인, 평균 진입가, 절대 손절선 또는 적용된 손절률, 해당 코인의 throttle/cache 시각, 이후 유효 시세와 실제 SL 점검 시각.
3. **매도 실패 뒤 다음 점검**: SELL intent/order 식별자, 제출 결과(명시 거절·미제출·UNKNOWN), 부분체결 수량, OPEN/CLOSING 전이, 잔여 수량/포지션 ID, 보호 cache/marker 전후값, 이후 실제 SL 점검.

각 행에는 `observed_at`, `started_epoch`, boot/image, session/position ID, coin, source, event time, price freshness, handler result를 함께 둔다. 입력수신·SL 판정·승인·제출·체결·정산을 하나의 성공/실패로 합치지 않는다.

## 읽기 범위와 한계

- 이미 보존된 로그/파일부터 사용한다. 추가 읽기가 별도 관측 승인 범위에 포함되는 경우에만 위 필드의 최소 시간창을 조회한다.
- 소급 누락 보충, 가격 재요청, 이벤트 재생, 상태변경, 컨테이너/DB 변경은 하지 않는다.
- 기존 `input-sl-review-20261203/README.md`의 이번 기동 창에서 fallback 활성/실패·WS 재개·보유 포지션 SL 미점검 고정 로그 0건은 해당 창의 관측일 뿐, 주말 전체/연속 보호 증거가 아니다.
- `C2_NEW_POSITION_RESULT.json`의 격리 H2 재현은 새 포지션 stop predicate가 참이어도 같은 코인 이전 점검의 throttle 구간에서 새 세션의 `lastSlCheckAt`이 미설정으로 남는 한계를 보인다. 이는 재현된 코드 경계이며 실운영 사고나 손절 정책 변경 근거가 아니다.
- 현재 rollback 후보는 실패 복원/부분체결 범위의 검토용이다. 새 포지션 cache, WS/REST 이중 실패, timeout/UNKNOWN의 연속 보호를 해결했다고 보지 않는다.

## Additional G35 stuck-active-SELL observation fields (prepared only)

For an unresolved active SELL, include the SELL intent/order state and every observed state transition timestamp, intent/order `createdAt` and `updatedAt`, exchange and client order IDs, submitted/filled/remaining quantity, reconciliation or cancel outcome, the sibling position state and whether its existing protection line remains present, and the next actual `lastSlCheckAt`. This distinguishes a genuinely unresolved exchange order from a stale local marker without authorizing cancellation, retry, or release. No runtime request was issued by the development worker.
