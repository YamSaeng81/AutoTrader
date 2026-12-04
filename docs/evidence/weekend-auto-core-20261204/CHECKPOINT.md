# Codex core 체크포인트 — 총괄 직접 개입 후

## 완료된 단계

같은 C1 실패를 반복해 총괄이 예약을 잠시 비활성화하고 idle을 확인한 뒤 직접 수정했다. 원래 실패 offline-gate-r2/r3와 이전 구현은 보존했다. 운영 호출·설정·임대·세션·주문·배포0이다.

- claim_once.strict_json이 JSON 소수를 Decimal로 보존하게 수정했다. float 변환이나 오차 허용으로 단언을 약하게 하지 않았다.
- 배치 r01/r0/r00과 달력에 없는 날짜를 생성 전에 거절한다. Claude a61a77e6의 R1/R2를 보완했다.
- HOLD/error는 전체 원문 각각의 해시를 manifest에 묶고, 두 JSON의 의미가 같아야 한다. 줄바꿈/인코딩 표현까지 같아야 한다는 잘못된 가정은 제거했다. false를0으로 바꾼 오류 파일은 별도 타입 검사로 거절한다.
- 이전 배치의 최초 임대 파일은 정확한5필드·DYNAMIC:94·TTL90정수·first_grant=true·이전boot·소비~HOLD 시각 연결을 확인한다.
- ADMITTING/OBSERVING phase는 최초 임대 근거와 PID 연결이 실제로 맞는 경우만 수용한다. 부모 phase를 고치지 않는다.
- REAL 모드를 독립 expected/관측값 양쪽에서 확인한다. PAPER/null/unknown은 거절한다.
- 기본20/20·통합10/10 통과, 외부 호출0. 테스트 및 ROOT_RESULT/ROOT_SHA256SUMS를 참조한다. 같은 입력을 이유 없이 다시 돌리지 않는다.

## 다음 작업 우선순위

1. C1은 **아직 전체 완료가 아니다.** prepare/preflight의 소비 부모 경로를 독립 고정 절대경로에 연결하고, 상대/다른 부모·정션/심볼릭링크를 거절하는 호출부 계약을 구현한다. 현재 부품만으로 임대를 부여하지 않는다.
2. Claude R4/R5: 게이트 예외와 receipt 쓰기 실패에서 소비 흔적을 보존하고, 호출자가 분류를 놓치지 않게 한다. 새 반례/대조군을 먼저 추가한다. 실패한 표지를 지우거나 재시도하지 않는다.
3. 실제 러너 연결은 별도 후보로만 한다. 사용자 직접 최초 임대·현 상한/표지 보존·무보유/미결0·첫 부여 직전 재확인·기록실패 거절 계약을 유지한다. 현재 주말 예약 작업자에게는 운영 실행 권한이 없다.
4. C1이 외부 실제 운영 자료/결정에만 의존하면 후보를 명확히 미적용으로 고정하고 C2~C4 독립 작업을 진행한다. 의미 있는 작업이 남아 있는데 회신만 하고 끝내지 않는다.

## 매 실행 종료 전에

통과 여부와 무관하게 이 체크포인트에 원인·수정 파일·실행한 시험·실패/skip·다음 명령을 남긴다. 후보/실패 근거를 구분해 자기 브랜치에 소규모 커밋·일반push한다. 커밋하지 않으면 Claude는 새 범위를 검토할 수 없다. main과 다른 작업 사본은 수정하지 않는다. 지시를 다른 에이전트에게 직접 재전송하지 않는다.

## Latest independent review recorded: d971786f

- Actual core HEAD at review start: a88beba3; working tree was clean. Latest main CORE_PROMPT and Claude round 7 evidence were inspected. Root baseline e685b234 and ROOT_RESULT were read from committed UTF-8 source.
- C1 G6/G7 are mitigated only for the offline seam. Real runner, user-direct first lease, and atomic server handoff remain unimplemented; operational use is prohibited.
- C2 rollback-protection.patch remains unaccepted. G8 LIVE parity is untested; G9 partial-fill/timeout rollback controls are absent; G10 caller transaction assumptions for runAfterCommit are unconfirmed. The DYNAMIC FAILED recovery H2 24/24 result supports only that scope.
- C1 G11: the adapter can block POST while Keeper records api_post_called=true/RENEW_CALL_FAILED and may repeat alerts. G12: replacing keeper.api can be bypassed by later reassignment. Audit semantics and adapter sealing remain offline-candidate limitations.
- C4 G13: Gradle summary 1620 tests/127 skipped differs from XML 1633/140 skipped by 13 skips; cause is unknown. G14: two compose binding tests failed because the file was absent, so those bindings were not validated. G15: compileJava was UP-TO-DATE; direct source-to-class binding is unverified. Do not repeat the existing 27-minute run.
- C3 has no new scan/runtime source. Do not regenerate identical aggregates. Keep missing fields in C3_GAPS.md.
- Completion criteria are unmet; WEEKEND_DONE is absent. No operational C1 transition without separate read evidence and user decision. Prepare LIVE parity and compose-inclusive validation as separate candidates; do not rerun the failed full build.
- Operational/SSH/DB/exchange/lease/session/order/deploy/cron/Telegram calls: 0.
