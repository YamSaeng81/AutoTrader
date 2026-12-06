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

## 이어서 수행 — 오프라인 러너 G11/G12 방어 (2026-12-04)

- 변경: `maintenance-claim-candidate-20261204/runner_candidate.py`에 지원 오프라인 진입점 `tick_offline()` 추가. attach 당시 keeper/API/pregrant identity가 그대로인지 확인하고 달라진 경우 Keeper tick 전에 `OFFLINE_KEEPER_BINDING_CHANGED`로 거절한다. 이 seam은 원자적이지 않으며 direct `keeper.tick()`을 보호하지 않는다.
- 시험: 해당 수정으로 영향받는 `python -m unittest -v test_offline_gate` 21/21 통과. 새 검증은 API 재할당과 falsy pregrant 재할당을 지원 진입점에서 거절하고 외부 API 함수 호출이 0임을 확인. 성공/재확인, 첫부여 직전 상태변경, 기록 실패 분류 테스트도 같은 파일에서 통과했다. 기존 27분 전체 빌드는 반복하지 않음.
- G11/G12 판단: 지원 러너 경로 내 오해 가능한 Keeper의 POST 시도 로그와 adapter 교체 우회는 거부한다. 보존 r9 코드와 직접 Keeper 호출은 변경하지 않았고, 동시 callback 변경·실제 서버 인수는 여전히 미검증이다.
- 수정 파일: 위 runner/test 및 후보 README. `claim_once.py`, r9 원문, 운영 파일은 수정하지 않음.
- 운영/SSH/DB/거래소/임대/세션/주문/배포/cron/Telegram 호출: 0.
- 미완료: C1 실제 보존자료/유효임대/프로세스/DB adapter 및 러너 인수, C2 G8~G10 LIVE/부분체결/트랜잭션 경계와 후보 수용 결정, C3 새 scan/원인 입력 부재, C4 기존 test count/compose binding/source-class 증거 차이. 전체 완료가 아니다.
- 다음: 변경 diff 검토 후 이 브랜치에서만 commit/일반 push. 이후 독립 C2 미완료 경계 또는 새 Claude 근거를 계속 확인한다. 사용자 직접 최초 임대·실제 배포는 금지된 상태 유지.

## 이어서 수행 — C2 보호 경로 회귀 확인 (2026-12-04)

- 소스 경계: `input-sl-review-20261203/README.md` §3의 기존 22건(신선도·REST 실패·실제 SL 점검 구분)과 pinned `bf2514f5a` LIVE/DYNAMIC 실시간 처리기를 읽어 재사용했다. 기존 22건은 재실행하지 않음. price freshness/validity 검사 후 throttle·보호선 첫 통과 판단, OPEN 포지션 처리 때만 `lastSlCheckAt`이 기록되는 순서를 확인했다.
- 재현: 고정 운영 소스를 개인 소유 임시 트리에 추출하고 H2/거래소 mock/기존 NetworkIsolationGuard를 사용했다. 명시적 SELL 거절 뒤 LIVE `CLOSING→OPEN` 복원 후 protection cache가 빈 상태에서 `rtStopLossLastCheckMs`가 남아, 첫 복구 시세가 SL 점검되지 않음을 재현했다. 첫 인보크는 작업 디렉터리를 잘못 잡아 `No tests found`였으며 제품/다른 컨테이너를 실행하지 않았음. 올바른 임시 트리의 고정 클래스에서는 수정 전 7개 중 3개 실패( LIVE 실패 복원, DYNAMIC 실패 복원, partial-fill 잔여 포지션 즉시 점검), 0 error/0 skip.
- 후보: `rollback-protection-live.patch`는 확정 FAILED/CANCELLED 뒤 커밋 후 LIVE throttle을 제거한다. `rollback-protection-dynamic-bounded.patch`는 DYNAMIC no-order/확정 실패와 확정 partial-fill 잔량에서만 커밋 후 제거하고 timeout 경로는 보존한다. 고정핀+두 후보 뒤 같은 7개 7/7, skip0 통과. Partial fill 잔여 OPEN 보호 점검, timeout throttle marker 보존, LIVE/DYNAMIC transaction rollback marker 보존을 대조했다. JSON/XML/소스/patch 해시와 guard 결과는 `c2/C2_REVIEW_RESULT.json` 및 `c2/h2-*.xml`에 기록.
- 외부 경계: NetworkIsolationGuard installed; blocked external attempts 0; 허용된 로컬 DNS nameserver probes 3. DB는 임시 H2만. SSH/운영DB/거래소/임대/세션/주문/배포/cron/Telegram 호출0. 패치 미채택, 이미지/배포0.
- 범위 제한: LIVE timeout, 장기 UNKNOWN, WS/REST 소스 실패 시 실제 연속보호, 신규 포지션이 마지막 전체점검 직후 열린 경우는 확정하지 않았다. `runAfterCommit`은 해당 시험의 트랜잭션 커밋/롤백으로만 확인했다. C4의 기존 27m54s 전체 검증은 exit1과 시험수/skip 차이가 남아 있어 반복하지 않았다.
- C1 상태: 오프라인 runner G11/G12 지원 진입점 방어는 앞 회차에서 21/21 통과했지만 실제 보존 프로토콜·유효임대/process/DB adapter·운영 handoff는 미구현이며 적용 금지.
- 다음: 결과·후보 해시와 이 체크포인트를 현재 브랜치에서만 커밋/일반 push한 후, C3 고정 저장 원천과 최신 Claude 증거를 읽는다. C2 패치는 미채택 후보로 남긴다.

## 이어서 수행 — Claude G16/G17 runner 반례 (2026-12-04)

- 최신 독립 근거 `YamSaeng81/catwk-review-1204`의 `0f8a903b`를 `git show`로 확인했다. G16은 기존 adapter 직접 차단 assertion이 지원 entry 거절 assertion으로 교체된 시험 범위 약화였고, G17은 synthetic GET callback이 tick 도중 `keeper.api`/`pregrant`를 재할당해 POST까지 도달하는 반례였다.
- 수정: `runner_candidate.py`의 read-only GET adapter가 원래 GET callback 반환 직후 `keeper.api` identity를 다시 검사한다. 바뀌었으면 offline API/pregrant로 복구한 뒤 `OFFLINE_KEEPER_BINDING_CHANGED_DURING_CALLBACK` 예외를 내고 Keeper가 POST 단계로 진행하지 못하게 한다. 동시 변경/원자성/실제 handoff를 보장한다고 주장하지 않는다.
- 시험 변경: adapter가 falsy pregrant 뒤에도 backing API에 쓰기 메서드를 넘기지 않는 기존 assertion을 복원했다. 별도로 `tick_offline()`의 사전 falsy-pregrant 재할당 거절과 GET callback 도중 API/pregrant 재할당 차단을 각각 시험한다.
- 검증: `python -m unittest -v test_offline_gate.RunnerBoundary` 7/7 통과, skip0. 첫 시도는 새 guard의 실패 분류가 `RENEW_CALL_FAILED`가 아니라 `LEASE_VIEW_READ_FAILED`임을 확인하면서 기대 assertion 1건이 불일치했고, 이에 맞게 시험 기대를 정리한 뒤 재실행 7/7 통과했다. C1 전체 24/24와 통합 21/21은 반복하지 않았다.
- 한계: 직접 `keeper.tick()`에서는 falsy pregrant가 POST adapter에 도달해 Keeper 내부 `api_post_called=true`로 기록될 수 있으나, read-only adapter가 backing API의 POST를 막는다. 일반 r9 Keeper/log 의미, 동시 thread 변경, 실제 운영 handoff는 수정/검증하지 않았다. `tick_offline()` 지원 경로만 후보 경계다.
- C3 확인: 현재 `main`은 `dd44c3dc314d4359d8efbb68464be3ff2d8317e3`; `segments_checked_v2.py`와 A2 원천 3개는 기존 `C3_SOURCE_INDEX.json`의 고정 SHA-256과 모두 일치했다. 새 스캔 원천은 없어 집계·시험을 재생성하지 않았고 `C3_GAPS.md`의 누락 필드 상태를 유지했다.
- C1 보존 원천 대조: `input-integrity-deploy-20261204/actual-files/new-record.json`이 이전 handover 소비 원문 SHA `7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7`를 참조하지만 저장소 `handover-consumed-20261203-r1.from-read.json`의 현재 원문 SHA는 `29021544b969a37b3cdde8a8eed08d58a5d66fd38e24e77942dbe73a3c1ed5fb`다. 서로 다르므로 실제 byte link로 인정하지 않는다. 정확한 기존 원문 회수·단일시각 현재 상태 관측 범위를 별도 요청 `C1_READ_REQUEST.md`에 준비했으며 실행하지 않았다.
- 운영/SSH/DB/거래소/임대/세션/주문/배포/cron/Telegram 호출: 0. 실제 임대·배포0.
- 미완료: C1 실제 보존자료·임대/process/DB adapter·원자적 handoff 부재, C2 후보 사용자 검토 및 나머지 WS/REST·timeout/UNKNOWN 실환경 경계 미확정, C3 필요한 서버 보존 필드 미수집, C4 기존 전체검증 exit1·13 skip 차이·compose test·source/class 연결 미해결. 전체 완료가 아니다.


## ??? ?? ? C2 G18/G19??? ??? cache (2026-12-04)

- Claude ?? C2 ??(`0c8d0061d`)?? G18 source hash ?? ??, G19 LIVE no-order/partial-fill ?? parity ??? ????. G18? `c2/correct_c2_g18_binding.py`? ?? ?? ??+?? ?? ???? ???? ?? JSON ??? ?????(?? ?? ??? ??). ?? live ??? `rollback-protection-live-failed-only.patch`? ????.
- LIVE G19 H2 ?? 2??: ?? 2/2 ??, ?? ? ??? ?? 2/2 ??, skip0. ?? ?? ??/?? OPEN? ????. ?? ?? ??, ??0, DNS ???3. ?? `c2/C2_LIVE_PARITY_RESULT.json`, ?? ???? `c2/run_live_parity_h2.py`. ???? ??, ?? ??/?? ?? ??.
- ?? ?? ?? ??? ???? ?? H2? ?? ??: ?? ???285 ?? ? ?? ???299.5? ??? ??299.4? ???? 5? throttle ??? ? ?? `lastSlCheckAt`? ?? ??. ???rollback ?? ? 1/1 ?? ?? ??, ?? ??0/DNS ???3. ??? ?? ?? ??(?? ??1?) ??? ????. ?? ?? ?? ?? ?? ?? cache ???? ???? ?? ??? ?? ???. `c2/C2_NEW_POSITION_RESULT.json`.
- ?? ??? probe? ? ??? ??(getStopLossPct ???)? ? ?? ??? fast-path ??? `h2-new-position-before-attempt-1/2.json`? ???, fixture? ?? ?? ?? ????.
- WS?REST ?? ?? 22??? ????? ???. ? ? ?? ? ??? ?? ???. failed sell ? ?? ??? ?? C2 ?? ? LIVE G19 ???? ?? ??.
- ?? ?? ?? ??? 27m54s exit1, compose ?? ?? 2?? XML/Gradle skip ? ?? ??. ?? ??. ?? ?? ??/???/??0. C2? ??? ??? ?? ?? ?? ??.
- LIVE parity H2 ? ???? ???? ???? proxy ??? private ??? repository ???? null? ? ??? ??? ???. ???/?? ??? ??? `c2/h2-live-parity-before-attempt-1.json`? ????. ?? ???? reconcile ??? ?? ? ???? ? ?? ???? ???? baseline 2/2 ????? 2/2 ??? ????.
- C3 ???: ?? `main` ?? watched-defect ??? `2836d8fb`?? `segments_checked_v2.py` ?? SHA-256? ???? `fe6f7bdc?`? ????. ? scan/????? ?? ??/??? ???? ???. main? README/?? ??? present-marker? unknown?? ???? ?? ??? C3 ?? ??? ?? ??? ??? ??.
- C4: ?? ??? ?? H2 ?????. ?? ?? 27m54s exit1 ??(2 compose ?? ?? ??, XML? Gradle summary ? 13 skip ??)? ??? ???? ????? ???. ??? ?? ??/??? ??? ????.

## Resume note — ROOT integrity and C2 transaction boundary (2026-12-04)

- Resume base: HEAD `28401da8ee1b3fd700498fff4c82267d8db91834`, branch `YamSaeng81/catwk-core-1204`, upstream matched, worktree clean.
- The actual SHA-256 of `docs/evidence/maintenance-claim-candidate-20261204/ROOT_RESULT.md` is `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`, matching `ROOT_SHA256SUMS`. Keep that historical manifest unchanged; later G16/G17 runner/test changes explain current hash divergence.
- Latest Claude review branch HEAD is `26d0e2e76`. `git show` confirms the C1 retained-source hash gap: the consumed record SHA and repository fixture SHA differ, so do not claim byte identity. No new preserved raw source or observer snapshot was read.
- C2 transaction inspection: pinned `bf2514f5a` `LiveTradingService.reconcileClosingPositions()` is a public `@Scheduled(fixedDelay=5000) @Transactional` method. Candidate `runAfterCommit` removes the throttle key only in `afterCommit` when synchronization is active; the prior H2 rollback case already established that rollback preserves the marker, so it was not rerun. No additional reproducible defect was found in this caller path. Arbitrary external callers and live operational state remain unverified.
- WS/REST evidence: reused `input-sl-review-20261203/README.md` §3 and the existing 22 fixed XML tests without rerunning them. This work window supplied no new raw fallback activation/failure, WS recovery, or held-position SL-miss logs. Actual continuous protection during dual-source failure remains unverified. Needed fields: event time, coin, source, price freshness, REST result, event-handler result, `lastSlCheckAt` before/after, and contemporaneous OPEN/CLOSING position identity.
- Remaining: C1 requires the exact preserved historical bytes plus observer-owned single-time process/lease/DB evidence before semantic transition/handoff can close. C2 patch acceptance, live WS/REST protection evidence, and review of the new-protection-line cache limitation remain. C3 has no new scan/runtime source. C4 retains the known full-test failure/skip-count discrepancy and unverified compose binding/source-class evidence. Operational/SSH/DB/exchange/lease/session/order/deploy/cron/Telegram calls: 0.
## Resume note — C3 source pin and C4 compose-binding follow-up (2026-12-04)

- C3 main is `dd44c3dc314d4359d8efbb68464be3ff2d8317e3`; latest change touching `segments_checked_v2.py` is `2836d8fb` (`Treat present watched-count defect markers as unknown`). Raw `git show main:.../segments_checked_v2.py` SHA-256 is `fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879`, matching `C3_SOURCE_INDEX.json`. No new scan/runtime source exists; C3 result, tests, and aggregate were not regenerated. `C3_GAPS.md` already lists the missing period/session/input/judgment/authorization/submission/fill/settlement fields.
- C4 follow-up: prior full `:web-api:test :web-api:bootJar` remains exit 1 and is not repeated. Its two compose-binding failures were due to `docker-compose.prod.yml` omitted from the isolated `git archive` scratch tree; the pinned file exists at the source commit (blob `31cc9c0d213dc5bd3e848a11f4484c01f62708ac`, raw SHA-256 `04a72a3fcd15132e6da4914955c8699a58e78712f39d2889f528af4616d42fa0`). Added that exact file only to the self-owned `%LOCALAPPDATA%/Temp/catwk-core-c2-*` scratch tree, then ran only the two previously failing compose-binding tests from that scratch root with `TEST_NET_GUARD=on`, `--offline`, and `--rerun-tasks`: 2 tests, 2 successes, 0 failures/errors/skips. Guard installed; blocked external attempts 0; JNDI and own-interface probes 0. XML and `C4_COMPOSE_FOLLOWUP.json` are preserved under `c2/c4-compose-followup/`.
- Attempt accounting: two earlier targeted invocations used the wrong working directory and are excluded from evidence; the first did not select the requested tests, and the second ran in the checkout rather than pinned scratch. The recorded pass is the subsequent invocation after explicit `Push-Location` into the pinned scratch root. The original full build remains failed; this targeted pass does not reclassify it as a full pass. Candidate source-to-class binding remains unverified: the targeted compile saw pinned baseline source, not the rollback candidate.
- C4 remaining: Gradle/XML skip count differs by 13 for the original full run, runtime image digest absent, and no final full build/image/deploy evidence. No new operational or server call.
## 이어서 수행 — 오프라인 runner 소비 실패 분류 보존 (2026-12-04)

- 추가 반례: `FileOnlyRunner.before_first_grant()`가 preflight 오류를 저장할 때 `consumed=None`을 고정 기록했다. 앞서 `prepare()`가 성공해 claim이 이미 생성됐거나, post-claim gate/receipt 실패가 `ClaimFailure(consumed=True)`로 반환된 경우에도 runner의 후속 실패 보고가 소비 상태를 잃었다. 표지는 남아 있어도 호출자 분류가 불완전했다.
- 수정: `runner_candidate.py`가 성공 prepare 및 `ClaimFailure(consumed=True)`를 `_claim_consumed`에 보존하고 preflight 실패의 `last_failure.consumed`로 전파한다. 표지 제거·재시도 없음.
- 회귀: `RunnerFailureReport` 2건 + `RunnerBoundary`의 first-grant state-change 및 reparse 사례, 4/4 통과, skip0. 첫 호출의 2개 잘못 지정된 unittest selector는 loader error로 기록하고 성공에 합산하지 않았다. 올바른 selector로 다시 실행한 결과만 4/4 통과다. `C1_RUNNER_FAILURE_FOLLOWUP.json`에 현 runner/test 해시와 결과를 기록.
- 전체 C1 suite는 반복하지 않았다. 운영/SSH/DB/거래소/임대/세션/주문/배포/cron/Telegram 호출0. 실제 임대·배포0.

## Follow-up — Claude G24 classification and C4 evidence correction (2026-12-05)

- Inspected latest independent review commit `b1598325a` with `git show`. When a second runner sees `PREDECESSOR_ALREADY_CONSUMED`, the marker is preserved but `last_failure.consumed=None`; Claude recorded this as G24.
- Fix: `runner_candidate.py` classifies only the exact `Refused('PREDECESSOR_ALREADY_CONSUMED')` as known consumed and reports `consumed=True`. Other `Refused` errors remain unknown. No marker removal, retry, or actual lease.
- Regression: targeted `RunnerFailureReport` cases (pre-claim unknown, second runner, post-claim preflight failure, receipt write failure): 4/4 passed, skip0. The second runner leaves the original claim and receipt intact; a pre-claim refusal remains unknown. No full C1 suite or full build rerun.
- Also inspected Claude `0e99760a8` (G22/G23). `git archive bf2514f5a -- docker-compose.prod.yml` includes the compose file; the omission was in the recorded full-build scratch builder instead. `prepare_h2.py` archives a fixed whitelist that excludes `docker-compose.prod.yml`, and `run_c4.py` uses that builder's root from `H2_SCRATCH.json`; the two reported full-run missing-file failures are therefore explained by the scratch whitelist. The two compose-binding tests passed 2/2 in the compose-inclusive scratch tree.
- G22: recorded XML SHA values match the checked-out CRLF artifact bytes. Committed LF byte hashes are CapitalPoolRegistrationTest `3306dcbae7a528357112b06eb2aca70c05438f336395248a6cb3abf13dec9588` and SupervisionLeaseConfigTest `8e470560b973563bba9a4a65139e5d7756e1aa796891156837117fc514e9726c`; both are now recorded in `C4_COMPOSE_FOLLOWUP.json`.
- C4 remains incomplete: original full `:web-api:test :web-api:bootJar` exit1, 13-count Gradle/XML skip discrepancy, and source-to-class binding unverified. The 27-minute full run was not repeated. Image/deploy and operational calls: 0.
- C1/C2/C3 outstanding items and external/user decision dependencies remain open. Operational/SSH/DB/exchange/lease/session/order/deploy/cron/Telegram calls: 0.

## C2/C3 follow-up — bounded cache window and pinned source (2026-12-05)

- Re-read the existing C2 preserved results and the pinned `bf2514f5a` `LiveTradingService` path around `firstHit`, per-coin `rtStopLossLastCheckMs`, and `recordSlCheck`. The H2 scenario already demonstrates the bounded new-position case: an existing same-coin scan establishes the cache, a new session opens with a stop at 299.5, and a valid 299.4 event crosses the predicate while the throttle returns before that new session gets `lastSlCheckAt`. The 1/1 baseline and candidate results are preserved in `C2_NEW_POSITION_RESULT.json`; not rerun. This establishes a possible within-window delay, not a live incident or permission to alter strategy/SL rules. Existing rollback patch does not cover it.
- WS/REST fallback failure, WS recovery, `lastSlCheckAt` for a held position during source failure, and sell-failure next-check live evidence are not present in the preserved input review. Prepared `C2_READ_REQUEST.md` for a separate authorized observer with exact fields and no-trigger/no-write boundaries; not executed.
- C3 main pin reconfirmed: `main=dd44c3dc314d4359d8efbb68464be3ff2d8317e3`, latest parser change `2836d8fb`, raw parser SHA256 `fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879`, matching `C3_SOURCE_INDEX.json`. No new scan/runtime source; aggregate and tests were not regenerated. Existing `C3_GAPS.md` remains the required field list.
- C2 patch acceptance and live evidence remain external decisions. No product strategy or stop-loss threshold changed; no operational calls.

## Follow-up — newly preserved main runtime snapshot (2026-12-05)

- `origin/main` advanced to `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`; latest `CORE_PROMPT.md` SHA remains `26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2`. Relevant plan files did not differ from local `main`.
- Read the new preserved `final-runtime-101045065045Z.json` by `git show`, raw SHA `c361e57816f0c616f2d5a98cab70eb5f1ed181e58c655470c621f9eeb0cbe502`, and confirmed its SHA256SUMS entry. It is a 2026-12-04 19:10:44.999 KST historical point: #203/#94 RUNNING, orders 0/2, positions/pending/cleanup 0, DYNAMIC:94 lease granted_once true, product/source/image/boot and observer/watchdog match fields recorded, plus the bound cap totals. It reports the first-grant event after the earlier USER_EXECUTION_REQUIRED status; it does not authorize another grant or establish current state.
- This snapshot still lacks `/proc` command lines and exact predecessor `handover-consumed` bytes/hash. The referenced-versus-fixture raw digest mismatch remains unresolved and blocks C1 acceptance. Recorded its historical limits in `C1_READ_REQUEST.md`.
- A read-only `git grep` over `origin/main` evidence located the referenced predecessor digest only in `new-record.json`; the evidence tree has only the mismatching `from-read` fixture, not the exact raw predecessor file. The observer snapshot clarifies the earlier `USER_EXECUTION_REQUIRED` to first-grant sequence at a later timestamp, but is not current state and does not remove this byte-level blocker.
- `C3_GAPS.md` now notes this one-point observer snapshot and why it cannot establish transaction-stage causality or fill the existing seven-category gaps. No aggregate/test was regenerated. The parser source SHA remains the pinned value in `C3_SOURCE_INDEX.json`.
- Latest Claude review `14f8ad3d` confirms G23's scratch whitelist cause from the preserved builder script; no new counterexample. No main branch or other working tree changed; operational calls remain 0.
- Newest Claude review `f654f41d` independently confirms the typed refusal is a `Refused` subclass, the existing assertion only strengthened, and re-ran claim 24/24 plus gate 26/26 with no skips; its former Q12 assertion still fails only because it expected `consumed=None`. No new counterexample. This independent run is evidence, not a new run by this worker.
- Newest Claude review `4319cebc` found G25 in my wording: the referenced predecessor digest appears in both `actual-files/new-record.json` and `status.json`, not only the former. Confirmed with `git grep` on `origin/main`; tree-name search still finds only the mismatching fixture and no raw predecessor copy. Corrected `C1_READ_REQUEST.md`. The missing exact bytes and acceptance blocker are unchanged.

## Follow-up — Claude G24 typed-classification review (2026-12-05)

- Latest independent review `d602bc99b` confirmed G22–G24 corrections and independently reran the core claim/gate suites (24/24 and 26/26). Its own G24 assertion now fails because it expected the old `consumed=None`; the report notes one remaining low concern: the new branch classified consumption by matching an exception message.
- Replaced that text inference with typed metadata in candidate `claim_once.py`: `PredecessorAlreadyConsumed(Refused)` carries `consumed=True` while preserving the existing refusal text. `FileOnlyRunner` now uses the exception metadata already handled by its generic consumed-state path. No grant, cleanup, retry, or production integration was added.
- After the typed change, `python -m unittest -v test_claim.Claim test_offline_gate.RunnerFailureReport` passed 24/24, skip0. This reran the claim suite affected by `claim_once.py` and the runner failure-report cases; the full gate/integration suite was not repeated. `C1_G24_FOLLOWUP.json` records source hashes and results. Historical `ROOT_SHA256SUMS` remains unchanged; the file now records baseline and candidate `claim_once.py` hashes separately.
- Operational/SSH/DB/exchange/lease/session/order/deploy/cron/Telegram calls: 0.

## Follow-up — Claude G25 closeout and remaining C2 boundary (2026-12-05)

- Inspected latest independent review commit `c0b234a4` with `git show`. It records G25 as resolved: the predecessor digest occurs in both `new-record.json` and `status.json`; the exact raw predecessor bytes are still absent. Remaining review items are G10', G11, G13, G15, and G21. No new code counterexample or test result was reported by that commit.
- Re-read the pinned C2 event path and its preserved H2 result. The same-coin new-position cache window is reproducible; the existing test demonstrates that the stop predicate is true while `lastSlCheckAt` remains unset during the throttle interval. A safe candidate must bind invalidation to confirmed entry/fill commit across LIVE and DYNAMIC and preserve rollback/UNKNOWN semantics. Current rollback candidates and probe do not cover that lifecycle, so no product patch was applied and the defect is not represented as fixed. WS/REST dual-failure, held-position timing, and sell-failure live evidence remain observer-owned and uncollected; `C2_READ_REQUEST.md` remains a request only.
- C1 remains blocked on observer-owned current execution/process/lease/DB evidence and exact predecessor bytes. C3 has no new scan/runtime source; aggregate/tests were not regenerated. C4 remains incomplete: original full `:web-api:test :web-api:bootJar` exit 1 and 13-skip discrepancy stand; compose-bound tests passed separately 2/2, but candidate source-to-class binding remains unverified. No full rerun or operational call was made in this continuation.
- No tests were repeated. No production/SSH/DB/exchange/lease/session/order/deploy/cron/Telegram calls; actual deployment remains 0.

## Follow-up — C4 candidate source/class binding (2026-12-05)

- Reconstructed the pinned `bf2514f5a` tree in a new isolated temp directory, applied the current `rollback-protection.patch`, and verified its resulting `DynamicTradingService.java` SHA-256 equals the candidate source SHA recorded by C4 (`a702e2eccf8fb29240ee74852bac1ceaca4965f26065853b61ec8c9ea7f0781d`). Ran only offline `:web-api:compileJava --rerun-tasks --no-daemon`: BUILD SUCCESSFUL, 6 actionable tasks executed; no tests ran.
- SHA-256 of the newly compiled `DynamicTradingService.class` and the same class entry in the preserved C4 candidate JAR both equal `20e42fe8d2f06cda5632c556bbf572705d2e2cee8a90d122e53ed7a371509475`. This closes G15 for this specific candidate service class/JAR binding; it does not prove the entire JAR or full test suite passed.
- Provenance caveat: current committed `rollback-protection.patch` raw SHA-256 is `18ff8afc1ce5ba0381e9e618086b3545921e83c0818fb81118faba7331926d57`, while historical `C4_RESULT.json`/`CANDIDATE.json` record `d8ba30bb7d1f60fa81f8a82405e2d049685f5957d42d45fe0cdb788c9a6a2cc7`. The source bytes and class bytes match, but the exact patch bytes used in that earlier run are not established; the old result files remain unchanged.
- `C4_SOURCE_BINDING.json` SHA-256 `e6438732d6a95951a9dd511bf4e6c215ec9d5e1f7f8e79160895f9c4875850c1`; compile log SHA-256 `a8c502469d2d3423ba688ef9cd8c63c231c25c1971197cf6871fcefe00fd021f`. The original full build remains exit 1 with unresolved 13-skip discrepancy and is not reclassified; compose tests remain a separate 2/2 pass. C4 is incomplete.
- No operational calls or deployments. No full suite or existing test was rerun.

## Follow-up — Claude G20 evidence-binding correction (2026-12-05)

- Inspected latest Claude review `9bbb5a41` with `git show`. It found G20 omitted from the prior open-item list; G20 correctly remained open because `record_live_parity.py` treated raw LF-vs-CRLF hash inequality as proof of candidate source change.
- Fixed the recorder to preserve the historical `C2_LIVE_PARITY_RESULT.json` and write a separate `C2_LIVE_PARITY_BINDING_FOLLOWUP.json`. It now checks the pinned/candidate raw hashes against the historical record, normalizes line endings, then requires a real source difference after normalization. The normalized hashes differ (`fde0c3e1…e7b264` vs `b89b9c61…afaf634`); the 45-line unified diff confirms candidate source changes remain. Saved XML/guard counts remain baseline 2 fail/no skip and candidate 2 pass/no skip; tests rerun 0, operational calls 0.
- Recorder SHA-256 `73818dccbffdbdaf7ff4294d6eb799088ac86e97261d0a40612e2d0e1317e8b6`; follow-up JSON SHA-256 `05de7e49668e86938e3672b226534e6f04281f62718fb9e3bdf9a7f0704c8b38`. G20 is resolved as an evidence-binding issue; the prior report and test outputs remain unchanged.
- C4 source/class binding for the Dynamic candidate is now directly confirmed by the preceding offline compile follow-up, but the full build/skip discrepancy and historical patch-byte provenance remain unresolved. Other open review boundaries: G10', G11, G13, G21. C1 exact predecessor bytes/current observer data, C2 live source-failure evidence/new-position cache acceptance, and C3 new scan/runtime sources remain external/missing. No deployment or operational call.

## Follow-up — Claude review of G15/G20 and normalized C4 source hashes (2026-12-05)

- Inspected latest Claude review `1825bb3b` with `git show`. It independently confirms G20's LF-normalized source hashes and G15's Dynamic service class hash against the preserved JAR; both are resolved within the recorded scope. It reports the existing full suite was not rerun and open items are G10', G11, G13, G21.
- Added `C4_SOURCE_BINDING_NORMALIZED.json` as a supplement (original binding record unchanged). Candidate source hash after CRLF/CR→LF normalization is `b01aa6c1467dcf6c8e75e3fe686e8536c733254114b85ce14bd496f8cc2f1f98`; pinned hash is `427c4862b734cafa363e6f0d4efce4b0c2f93637cb57007265a41f6cc00d83da`; they differ. Both newly compiled and JAR class bytes remain `20e42fe8…1509475`. Supplement SHA-256 `54355d8297e9f1e2ffee3f446ad1c1383dcbe69e0d11dd628a553d2fdbf9ca74`.
- C1 exact predecessor bytes and observer-owned current state remain unavailable; C2 new-position cache issue remains reproducible but unaccepted, while WS/REST/live evidence is uncollected; C3 has no new source. C4's original full build failure and 13-skip discrepancy remain unresolved; no full-suite pass is claimed. No operational calls/deployments.

## Follow-up — Claude G26 hash-basis correction (2026-12-05)

- Inspected latest Claude review `eb7147fc` with `git show`. G26 confirmed the earlier `related_record_sha256` (`e6438732…`) described CRLF worktree bytes, while committed `C4_SOURCE_BINDING.json` bytes hash to `b99da2002d3dfb124ea1ea161fd4250f67faacf2c3a4e6fbafde8e5d0297c1d1`.
- Corrected `C4_SOURCE_BINDING_NORMALIZED.json` to identify the path and basis explicitly, store the committed-byte SHA from `git show HEAD:path`, and retain the worktree raw hash as a separately labeled audit value. The supplement is written with LF bytes; its current SHA-256 is `4edc910d136a3669423400b2c6a332fa5423a0bd1778ee6f344492991f2b9297`. The previous revision remains available in Git history. This closes G26 for the current supplement; no tests/builds rerun.
- Remaining review boundaries are G10', G11, G13, and G21. C1 exact predecessor bytes/current observer state, C2 live source-failure evidence and new-position cache disposition, and C3 new scan/runtime sources remain missing or observer-owned. C4 full validation remains failed/incomplete with the 13-skip discrepancy; no deployment or operational calls.

## Follow-up - Claude G26 review and G10-prime call-path audit (2026-12-05 00:59 KST)

- Inspected latest independent review commit `9da445aa` (`Record core e98b4aa8 reviewed: G26 resolved`). Its README/progress confirms G26 is resolved for the corrected normalized-source supplement; no new counterexample or test result was reported. Open review items remain G10-prime, G11, G13, and G21.
- Re-read pinned `bf2514f5a` `DynamicTradingService.java` and the exact candidate hook in `rollback-protection.patch`. `runAfterCommit` was added only in `reattachRolledBackPosition`; its callers are the transactional `reconcileDynamicClosingPositions` / `reconcileDynamicGhostPositions` paths, including `finalizeDynamicSell` partial-fill reattachment. The reviewed paper path reaches `executePaperSell` via `executeSell` (transactional), or the transactional `stopSession` / `emergencyStop` -> `closeOpenPositions` path. `processTick` is invoked through its transactional self proxy; the realtime handler is transactional. Thus the reviewed candidate hook's supported source call paths carry an active transaction; the immediate-callback concern on the paper path is not reproduced in this pinned call graph. Mark G10-prime resolved for these inspected call paths only; no test was run and no product source changed.
- G11 remains a documented offline-candidate boundary: supported `tick_offline()` rejects reassigned bindings before Keeper tick, while direct `keeper.tick()` can cause Keeper's `api_post_called` attempt flag to be true even though the read-only adapter prevents a backing POST. The supported runner seam is not atomic and does not guard arbitrary direct calls. No operational lease is claimed.
- G13 remains unresolved (original full Gradle summary vs XML differs by 13 skips); the prior full build remains failed and is not repeated. G21 remains a reproduced bounded new-position protection-check delay, not accepted/fixed. C1 still needs exact predecessor bytes and observer-owned current process/lease/DB state; C2 still needs observer-owned WS/REST failure/recovery and held-position timing evidence plus disposition of G21; C3 still lacks new scan/runtime source; C4 remains incomplete. No tests/builds rerun, no operational calls, and actual deployment remains 0.
- Resume identity: branch `YamSaeng81/catwk-core-1204`, HEAD before this note `e98b4aa840a4753564d23348994ef2b037cfa69c`, upstream matched and worktree clean. Latest `origin/main` CORE_PROMPT SHA-256 rechecked as `26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2`; ROOT_RESULT integrity remains the previously verified `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`.


## Follow-up - C4 historical artifact provenance check (2026-12-05 01:00 KST)

- Read the preserved full-run `test-results.zip` without executing tests: 248 XML files aggregate to 1,633 total / 2 failures / 140 skipped / 1,491 successes. The saved Gradle console summary remains 1,620 total / 2 failures / 127 skipped. All ZIP entries carry the same archive timestamp, which does not establish whether 13 XML cases were stale; G13 remains unresolved.
- Searched all Git-reachable revisions of `c2/rollback-protection.patch`: one revision is present (`f1fb6fbf`), with SHA-256 `18ff8afc1ce5ba0381e9e618086b3545921e83c0818fb81118faba7331926d57`; the historical result SHA `d8ba30bb7d1f60fa81f8a82405e2d049685f5957d42d45fe0cdb788c9a6a2cc7` is not present in reachable patch history. This narrows the evidence gap but does not prove the old run's exact patch bytes. Historical result files remain unchanged. No tests/builds rerun.
- Current own branch after the prior checkpoint commit: `YamSaeng81/catwk-core-1204`, HEAD `72322a9f`; no operational calls or deployment.


## Follow-up - C2 pinned-source event and fallback boundary audit (2026-12-05 01:01 KST)

- Read-only inspection of pinned `bf2514f5a` `LiveTradingService`, `DynamicTradingService`, and `RealtimeProtectionDispatcher`; no test was run. The REST fallback is scheduled every 5s, activates after 30s of global WS unhealthiness, queries the current LIVE+DYNAMIC subscription union, validates each response item independently (string market and positive numeric price), then publishes a realtime event. A malformed/failed item is skipped/logged; a request-level exception logs one fallback failure. The source explicitly leaves per-coin silence unhandled when other WS ticks keep the global health signal fresh.
- `lastSlCheckAt` is written inside the event handlers only after a valid positive price and matching OPEN position are found, immediately before stop/take-profit evaluation. Therefore fallback fetch, event publication, or dispatcher acceptance alone is not evidence of a completed SL evaluation. Dispatcher counters document processing attempts, not protection completion. This establishes code semantics only; no new preserved runtime logs establish actual check times, a live dual-source outage, WS recovery, or post-sell-failure next-check behavior. Keep those observer-owned fields outstanding.
- New position same-coin throttle window remains the existing reproduced H2 limitation (G21); no threshold/strategy changes or product patch were made.


## Follow-up - Claude G27 correction and patch-byte verification (2026-12-05 01:06 KST)

- Inspected latest independent review commit `1f2ae7ef` against core `63f286ce`. It confirms G10-prime resolved for the statically inspected call paths and identifies G27 as a line-ending provenance correction.
- Independently normalized the committed `rollback-protection.patch` bytes: LF SHA-256 `18ff8afc1ce5ba0381e9e618086b3545921e83c0818fb81118faba7331926d57` (935 bytes); converting those exact bytes to CRLF yields SHA-256 `d8ba30bb7d1f60fa81f8a82405e2d049685f5957d42d45fe0cdb788c9a6a2cc7` (953 bytes), exactly matching the historical `C4_RESULT.json` / `CANDIDATE.json` value. This explains the provenance difference as autocrlf and resolves G27 for patch-byte identity; historical records remain unchanged.
- G11 (direct Keeper tick/audit semantics), G13 (13-test/skip discrepancy), and G21 (bounded new-position protection-check delay) remain open. C1 still depends on exact predecessor bytes and observer-owned current state; C2 still depends on observer-owned runtime evidence and G21 disposition; C3 has no additional scan/runtime source; C4 remains failed/incomplete because the original full run exited 1 and G13 is unresolved. No tests/builds or operational calls were made; deployment remains 0.
- Resume identity: own branch HEAD before this note `63f286cef7e82e4c1c831b419d8097f8ba5cb779`, upstream matched and tree clean. `CORE_PROMPT.md` SHA-256 rechecked from `origin/main` is `26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2`; `ROOT_RESULT.md` remains verified at `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`.


## Follow-up - Claude review 27 and C3/G13 source inventory (2026-12-05 01:07 KST)

- Fetched and inspected latest Claude review commit `3200f3f3` (review of own `b85eb5fe`). It confirms the G27 CRLF hash closeout and the open list G11/G13/G21; no new counterexample or test result. Remote main remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`.
- Rechecked the pinned C3 source index and `origin/main` evidence tree. It contains the existing parser, tests, validation artifacts, and historical review notes, but no new scan/runtime event source. No aggregate, test, or identical result was regenerated. The existing `C3_GAPS.md` field list remains the handoff requirement.
- Re-read the preserved C4 XML archive and source inventory without running tests. The 13 skip difference still cannot be attributed from available artifacts; XML timestamps are uniform and do not establish staleness. G13 remains unresolved and the failed full run remains failed.
- No code or strategy change, test/build rerun, operational call, or deployment.

## Follow-up — weekend resume and C2 entry-fill boundary (2026-12-05 01:21 KST)

- Resume identity checked: branch `YamSaeng81/catwk-core-1204`, HEAD `34b9140691e5b03a5a9cb8a7130b1523da32ff4f`, clean tree, upstream matched. Latest `origin/main` is `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`; `CORE_PROMPT.md` SHA-256 is `26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2`.
- Read the actual root result from `docs/evidence/maintenance-claim-candidate-20261204/ROOT_RESULT.md` (SHA-256 `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`). It confirms the supervisor's baseline 20/20 + integration 10/10 and says full runner/protocol wiring and actual lease remain incomplete. The initially assumed `weekend-auto-core-.../ROOT_RESULT.md` path is not present; no substitute fixture was treated as the root result.
- C1 fixed-parent boundary is already present in `offline_gate.py` (`fixed_parent`, called by `prepare` and `preflight`) from commit `41ce5032`; existing tests reject alias/other-parent and reparse cases. No repeat run was needed. Raw predecessor bytes and observer-owned current process/lease/DB evidence are still missing; no actual lease claim is asserted.
- Fetched and read latest Claude review `8e7648b1` (review of core `34b91406`). It only checked the checkpoint, reports no new counterexample or test result, and retains G11/G13/G21 as open. A2–A4 were not duplicated.
- Additional read-only C2 source audit of pinned `bf2514f5a`: LIVE's new entry starts with size 0 and receives confirmed quantity through `OrderSettlementService.observeAndApplyBuyFill`; DYNAMIC REAL uses the same settlement accounting, while DYNAMIC PAPER fills in its own transaction. Realtime throttle caches are per-coin in the LIVE/DYNAMIC services. A remediation candidate therefore must be tied to a positive, committed fill and safely reach the correct cache(s); a naïve pre-submit reset or a racy one-shot clear is not established safe. No product patch was applied. G21 remains a reproducible bounded cache limitation, not accepted as fixed. WS/REST live-failure and held-position runtime evidence remains observer-owned.
- C4 remains incomplete: the sole full run exited 1 and its saved results have the 13-skip count discrepancy; two compose-file tests failed in that candidate run. Source/class binding and offline compile evidence remain scoped to the recorded candidate. No rerun was made, and no cause for the full-run discrepancy is inferred.
- C3 still has no new scan/runtime source; no aggregate was regenerated. No tests/builds or operational calls were made in this continuation; actual deployment remains 0. This is not a weekend closeout; do not create `WEEKEND_DONE.json` or `MONDAY_HANDOFF.md` yet.

## Follow-up — C4 G13 saved-result timestamp audit (2026-12-05 01:24 KST)

- Read only the preserved `test-results.zip` and `C4_EXIT.json`; did not rerun Gradle. Recorded full-run window is `2026-12-04T10:31:58.411038Z`–`10:59:52.939261Z`. The 248 JUnit XML suite timestamps span `10:32:10`–`10:59:50`; interpreted as UTC, every timestamp falls within that run window.
- Saved XML totals remain 1,633 tests / 2 failures / 0 errors / 140 skipped, while the saved Gradle console says 1,620 / 2 / 127. This weakens a stale-XML explanation but does not explain the 13-test/13-skip discrepancy. G13 stays unresolved; no skip was reclassified.
- Supplement `c2/C4_G13_TIMESTAMP_AUDIT.json` SHA-256 `c4f330f856e1b7e2641c8099c8def64241991a386225123949cff83bdf51888d`; archive SHA remains `e222a66873de834c8909881a4123463dbd8ef4c533de652c282b1a4785c6bbdc`. XML timestamps do not prove task provenance. No test/build, operational call, or deployment occurred.

## Follow-up — preserve C4 result archive in branch (2026-12-05 01:25 KST)

- Copied the existing 855,182-byte full-run XML ZIP into `c2/c4-full-test-results.zip`; source and preserved copy both hash to `e222a66873de834c8909881a4123463dbd8ef4c533de652c282b1a4785c6bbdc`. Updated the timestamp audit to point to the tracked copy; its current SHA-256 is `d0fdcddf3afd4554bfa249cf20be794a6e9373e1b22e935b8fa807e07a28f8c6`.
- This preserves the existing failed-run evidence only. No tests/builds were executed and the 13-skip discrepancy remains unresolved.

## Follow-up — latest main evidence and Claude round 30 (2026-12-05 01:33 KST)

- Refreshed `origin/main`; HEAD remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`, and `CORE_PROMPT.md` SHA-256 remains `26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2`.
- Read latest Claude review `0ce5ba09` of core `37b6a25b`. It confirms the committed XML ZIP SHA and independently reports all 140 skips are whole-class skips in 33 suites, with zero partial-skip suites and no reason messages. I independently reproduced those counts from the preserved ZIP. This makes class-level Gradle/XML accounting a plausible cause but does not identify the exact 13-count mismatch. G13 remains open; the two test failures are separate and no skip was treated as success. `C4_G13_TIMESTAMP_AUDIT.json` now records the suite distribution (committed Git blob SHA-256 `a3637994b46049a7dc54a982487b550967db927929d54bb2fbca7ec3f9f3cb9c`, computed from `git show`; a prior working-tree digest used CRLF-converted bytes). No tests/builds rerun.
- Latest main added a separately collected runtime snapshot through 2026-12-04 19:10 KST (`weekend-status-20261204-1852/final-runtime-101045065045Z.json`, SHA-256 `c361e57816f0c616f2d5a98cab70eb5f1ed181e58c655470c621f9eeb0cbe502`). It is historical read-only evidence, not a current-state assertion. It does not include the exact predecessor consumed bytes; main still has only the fixture whose SHA is `29021544…`, not the referenced `7cd34322…`. C1 remains blocked on exact raw bytes and a current observer-owned state read.
- The separate historical `latest-observer.json` sample at 2026-12-04 18:53 KST records `INPUT_GUARD_OPEN_AT_LAST_LOG` for `KRW-WLFI:H1`; it explicitly says this is not a live per-coin assertion. The 19:10 final snapshot's zero positions/active/pending do not establish current C2 WS/REST health, SL evaluation timing, or post-sell-failure behavior. G21 remains a reproduced but unaccepted candidate boundary.
- C3 source index still pins main's `segments_checked_v2.py` SHA-256 `fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879`; main's latest commit adds no watched-defect-review source. No aggregate was regenerated. No operational calls or deployments occurred.

## Follow-up — C1/C2/C3 evidence recheck (2026-12-05 01:34 KST)

- Refetched `origin/main` and `YamSaeng81/catwk-review-1204`; neither advanced beyond `c4bbc498` and `0ce5ba09`, respectively. The pinned CORE_PROMPT and C3 source index are unchanged.
- C1: targeted search of the preserved r9/evidence paths and exact referenced SHA still finds only the mismatching `from-read` fixture, not the raw consumed predecessor bytes. No attempt was made to infer or synthesize those bytes; C1 remains blocked pending that source and a separate authorized current-state observer read.
- C2: re-read the existing bounded-cache, LIVE parity, and observer request artifacts. G21 remains a deterministic H2 reproduction of a new same-coin position's stop check being delayed within the throttle window; the candidate patch does not cover the fill-to-cache lifecycle. REST fallback/global WS health and `lastSlCheckAt` handler semantics are documented from pinned source, but no preserved event stream proves live dual-source failure/recovery, actual held-position check times, or sell-failure follow-up. No product patch was accepted/applied and the observer request was not executed.
- C3: re-read `C3_GAPS.md` and its pinned source index; the 2026-12-04 historical one-time runtime snapshot does not fill period/session or input-to-settlement event links. No new scan/aggregate/tests were generated.
- C4: the class-level skip inventory is committed in `c19a645f` (audit JSON Git blob SHA-256 `a3637994b46049a7dc54a982487b550967db927929d54bb2fbca7ec3f9f3cb9c`, read from the index/blob; the earlier `2f8944e4…` value was the CRLF-converted worktree digest). It narrows G13 but does not reconcile 1,620/127 from Gradle with 1,633/140 in XML; the only full run still exited 1. No tests/builds were rerun. Worktree is otherwise clean; no operational calls or deployment.

## Follow-up — Claude G28 hash-basis correction (2026-12-05 01:39 KST)

- Inspected latest Claude review `96c7e908` of core `6ce40120`. G28 is confirmed: the prior audit JSON citation `2f8944e4…` hashed CRLF-converted working-tree bytes, while the committed LF blob is `a3637994b46049a7dc54a982487b550967db927929d54bb2fbca7ec3f9f3cb9c`.
- Corrected both checkpoint citations to name the Git blob basis and recorded the earlier worktree basis explicitly. The audit JSON itself and historical XML ZIP were not modified. The source SHA was calculated from `git show` bytes. No tests/builds or operational calls; G28 is resolved for this citation only, and G13 remains open.

## Follow-up — G13 saved-result inventory check (2026-12-05 01:44 KST)

- Read the retained Gradle temp result directory without running tasks. It contains only the two `CapitalPoolRegistrationTest` / `SupervisionLeaseConfigTest` XMLs and their small binary result files, matching the separately recorded `C4_COMPOSE_FOLLOWUP.json`; it is not the 248-suite full-run result set and cannot reconcile G13.
- The preserved compose follow-up attributes the full run's two failures to the scratch-tree whitelist omitting `docker-compose.prod.yml`; its separate two-case run passed 2/2, skip0. This narrows those failures to the candidate harness setup but does not convert the original full `:web-api:test :web-api:bootJar` run (exit 1) into a pass or explain the 13-test/skip difference.
- No tests/builds rerun. G28's citation correction is in commit `3bd849b1`; C4 remains incomplete.

## Follow-up — Claude round 32 (2026-12-05 01:45 KST)

- Inspected review commit `015d2210` of core `3bd849b1`. It confirms G28 is resolved for the corrected checkpoint citation; no new counterexample or test result is reported. It leaves G11/G13/G21 open and repeats the optional recommendation to standardize evidence hashing with `git show` blob bytes or `-text` attributes.
- The review predates the C4 saved-result inventory note at `d0a0b15d`; that note only describes existing temp files and does not change any test/build result. No tests/builds or operational calls were made; deployment remains 0.

## Follow-up — resume inventory (2026-12-05 01:47 KST)

- Resume identity: `YamSaeng81/catwk-core-1204` at `a0d14bb7`, clean and upstream-matched. `origin/main` remains `c4bbc498`; pinned `CORE_PROMPT.md` and `ROOT_RESULT.md` hashes remain `26fdc56e…a1dc2` and `62e2c56e…142e7`. Re-read START_HERE, current-plan §2/overnight rule, weekend PLAN C1–C4, and the checkpoint.
- Latest Claude review remains `015d2210` (review of `3bd849b1`): G28 resolved for that citation, no new counterexample. Main/Claude contain no newer evidence than the prior checkpoint.
- Read-only inventory of retained `%LOCALAPPDATA%/Temp/catwk-core-c2-*` test-result folders found only the previously documented focused C2 runs and the two-case C4 compose follow-up; no 248-suite Gradle binary result set was present in those folders. The committed XML ZIP remains the only full-run test artifact available here, so G13 cannot be reconciled from local saved results.
- No new C1 raw predecessor/current observer evidence, C2 runtime stream, or C3 scan source. No tests/builds or operational calls were made; no deployment. C1–C3 remain externally blocked and C4 remains failed/incomplete; no weekend closeout or Monday handoff created at this time.

## Follow-up — latest source and review pins (2026-12-05 01:52 KST)

- Rechecked source identities from Git bytes: `origin/main` CORE_PROMPT SHA-256 `26fdc56e…a1dc2`; `origin/main` `segments_checked_v2.py` SHA-256 `fe6f7bdc…d50879`; current core HEAD's `maintenance-claim-candidate-20261204/ROOT_RESULT.md` SHA-256 `62e2c56e…142e7`. The ROOT_RESULT is in this core candidate tree, not `origin/main`.
- Latest Claude review `4b12ce79` checks core `db8104b0` only and reports no new counterexample/test; it confirms the resume inventory and leaves G11/G13/G21 open. No newer main commit or watched-defect source appeared.
- No tests/builds, runtime reads, or operational calls were made. Current work remains dependent on the missing exact C1 predecessor and separate observer data; no completion/handoff artifact created.

## Follow-up — latest Claude review (2026-12-05 02:00 KST)

- Inspected review `23d4f689` of core `58e7b43a`. It is checkpoint-only and reports no new counterexample/test. It also noted the previous heading's “round 35” label did not match its review-cycle numbering; the heading is corrected without assigning a cycle number.
- `origin/main` remains `c4bbc498`; the CORE_PROMPT and C3 source hashes remain the previously pinned values. No new observer/raw-predecessor/scan source appeared. Open items remain G11/G13/G21. No tests/builds, runtime reads, or operational calls were performed; no deployment or closeout artifact.
- Review notes that further checkpoint-only repetitions add no evidence. Do not repeat this inventory absent a source/observer update or material code change.

## C2 G21 fill-cache invalidation candidate (2026-12-05 02:46 KST)

- Prepared an isolated candidate against pinned product source `bf2514f5a6cf79196c5ad65de667baf5ebd27497`; current product checkout files and all other worktrees remain unchanged. Candidate patch: `c2/new-position-cache-invalidation.patch`, SHA-256 `651d78b024fcbf17131d7d9439ecebd90b1144942bf4352f2778e984de826139`. Its zero-context diff avoids whitespace in patch context; a fresh pin archive accepted it with `git apply --unidiff-zero --check` and reproduced all candidate file hashes after application.
- Candidate emits an exposure-changed event after a positive committed LIVE/DYNAMIC REAL fill and after DYNAMIC PAPER's existing after-commit hook. Service listeners clear only their matching kind's per-coin protection lines/throttle; a generation check prevents an already-running older scan from restoring stale lines. No stop-loss threshold, predicate, or strategy rule changed.
- Verified patch application/hash reproduction against a fresh `git archive` of the pin. Targeted isolated H2: LIVE+DYNAMIC cache invalidation 1/1; stale in-flight scan rejection 1/1; each 0 fail/error/skip. Existing `NetworkIsolationGuard` installed, blocked external attempts 0, allowed local DNS probes 3/run. XML and guard summaries plus complete counts are in `c2/C2_NEW_POSITION_INVALIDATION_RESULT.json` and adjacent artifacts.
- Attempt accounting: two selector invocations were mistakenly launched with checkout as cwd and found no tests; one early prototype compile failed (`protectGeneration` missing in the Dynamic helper). None counted as tests. The corrected scratch-root targeted runs passed; no full build was performed.
- Limitation: tests publish the event directly, so they do not validate real settlement-event emission through a full fill transaction. Current checkout service files differ from the operational pin. Candidate is not accepted/applied; no image or deployment. Observer-owned WS/REST failover/recovery, actual SL-check timing, and sell-failure follow-up remain open. Request details remain in `c2/C2_READ_REQUEST.md`.
- C1 still awaits exact predecessor bytes and separate current-state observation; C3 still lacks new scan/runtime input; C4 retains the failed full run and unresolved skip-count discrepancy. No SSH/operational DB/exchange/lease/session/order/deploy/cron/Telegram calls.

## Follow-up - C2 settlement event path probe (2026-12-05 02:56 KST)

- Extended the review-only H2 probe to call `OrderSettlementService.observeAndApplyBuyFill` for a positive fill on a second LIVE session sharing the cached coin. The initial one-session fixture did not trigger the cross-session throttle scenario and failed 1/1; the failure XML and guard summary are retained. The corrected two-session probe passed 1/1, skip0, and confirms position size increased before the next price event immediately evaluated the new stop. Network guard: installed; blocked external attempts 0; permitted local DNS probes 3.
- Final candidate patch SHA-256 is `c8bb4ba32320624ed366a669bcd2278ef65a6a157f5f8dcf48e087fd667eeb0f`. The prior two focused cases used patch `5f55adc39c85b4788c6ca49dccf6014996abe25b593c6f5918fbc8e97a022eba`; all five production-file hashes are identical between those patches, and only the probe/test file changed. The settlement-path case ran against the final patch and probe SHA `80e5185105e1b964f73bab3bed45e9d70ce98f272510cf1e6e7f9a1ac6c2f327`.
- This closes the candidate's direct-event-only test limitation for the positive LIVE fill path. DYNAMIC REAL/PAPER full lifecycle is not established by this test. Candidate remains isolated and unaccepted/unapplied; no full build, image, or deployment. Observer-owned WS/REST failover/recovery, actual SL-check timing, and sell-failure follow-up remain open. Existing tests were not rerun.

## Follow-up - Claude G29/G30 review and non-atomic fill path candidate (2026-12-05 03:04 KST)

- Fetched and read independent review commit `a984079b1fcdba0cdccf29d350b679cc547115d4` (`G21 candidate sound post-commit, non-atomic buy path unpublished`). Static pin-source check confirmed G29: `OrderExecutionEngine.processFilledOrder` is a separate `@Transactional` `handleBuyFill` path, while the first cache candidate only emitted from `OrderSettlementService.observeAndApplyBuyFill`. G30 asked for a settlement/fill-to-event test rather than only direct event publication. G31 noted a theoretical synchronous listener exception after commit.
- Updated only the isolated candidate: generic positive shared-pool BUY handling now registers the exposure event after transaction commit; LIVE/DYNAMIC listeners are `TransactionalEventListener(AFTER_COMMIT, fallbackExecution=true)`. Candidate patch SHA-256 `079cd8eeaa6f38a6ff67ec90665390b2400d61e813889dd0e54fb9355a3a1484`; product checkout and other worktrees remain unchanged.
- Final-patch offline H2: non-atomic `LIMIT` BUY via `OrderExecutionEngine.processFilledOrder` 1/1 pass; a combined final-listener run covering direct invalidation, stale-scan rejection, and actual `OrderSettlementService.observeAndApplyBuyFill` passed 3/3. Both had skip0; guard installed, blocked external attempts0, three permitted local JNDI probes/run. XML and guard summaries retained.
- Two real failed probe iterations were retained: the first used same-session fixture and did not exercise cross-session throttle; the first G29 test expected size 19.6 instead of 10.8. Both were fixture/test assertion mistakes, corrected before final pass. Final JSON separates historical earlier-patch tests from final-patch test runs and records all failures. No full suite/image/operational calls.
- G29's code-path candidate correction and G30 fill-path evidence are now covered within the offline candidate. Actual production reachability of legacy/non-atomic fills is still unconfirmed; DYNAMIC REAL/PAPER full lifecycle remains unproven. G31 remains a low-probability unobserved listener failure edge. C2 still needs observer-owned WS/REST failure/recovery, actual SL-check timing, and sell-failure follow-up; candidate remains unaccepted/unapplied.

## Follow-up - Claude G32 same-session fixture audit (2026-12-05 03:15 KST)

- Fetched/read latest independent review `2d47a41d445804b71698f6efb566c2ca6a6aafff`; it confirms G29 candidate scope and keeps G32 open pending explanation of the first same-session probe failure.
- Inspected retained failed probe source and pinned product source without rerunning tests. The failing fixture inserted a second OPEN row into an existing LIVE session but did not update that session's `currentPositionId`. Pinned `DynamicTradingService.pickMonitoredPosition` selects the current position on duplicate rows (or oldest if the pointer is missing), so the handler did not select the test's inserted row. Normal REAL reservation and PAPER fill entry paths set the newly created position as `currentPositionId` before commit. This explains the fixture failure; it does not show an event-delivery failure.
- Duplicate OPEN rows remain a separate known boundary: pinned `DynamicDuplicatePositionTest` documents a prior incident, and the selector deliberately monitors only one row. The candidate does not change this behavior or establish protection for every duplicate row. No product patch is proposed because that would change the position-selection contract.
- Added `c2/C2_G32_FIXTURE_AUDIT.md` with this source-based explanation and evidence pointers. No test/build rerun; no product source or other worktree changed. G32 is resolved for the candidate's normal new-position fill claim; duplicate-row coverage remains explicitly open. WS/REST runtime recovery, actual `lastSlCheckAt` timing, and sell-failure follow-up still need observer-owned evidence. Candidate remains isolated/unaccepted; deployment remains 0.

## Correction - G32 is a product-path counterexample, not a fixture mismatch (2026-12-05 03:19 KST)

- The prior 03:15 note incorrectly treated the LIVE same-session failure as a fixture mismatch by applying DYNAMIC's `currentPositionId` rule to LIVE. Re-read the exact retained failed test: it creates two LIVE OPEN rows in one session; LIVE has no `currentPositionId`. Pinned `LiveTradingService.doOnRealtimePriceEvent` uses the repository's single-result Optional query, so duplicate rows throw before `recordSlCheck`. The failed XML is G32 evidence, not a harmless fixture error.
- Extended only the isolated candidate: LIVE handler now uses the existing ordered list query and applies the unchanged stop predicate to every matching OPEN row. The candidate still preserves failed-sell protection lines. A fresh-pinned-archive application/hash reproduction passed. Focused H2 for same-session duplicate LIVE rows plus committed settlement passed 1/1, failures0/errors0/skips0; network guard installed, blocked external attempts0, permitted local DNS probes3. XML SHA-256 `ccd41179faf8dd912a1df62229a9d75182d069d643428a287f65d06cd6f7e9be`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`; current patch SHA-256 `7b2e489fcd76ba06991649757b890f47b6b8c59f370f92e1b8e1e688253eb2f1`. Evidence: `c2/C2_G32_DUPLICATE_RESULT.json` and adjacent XML/guard files.
- One attempted corrected-probe run failed during fixture setup because its generated market name exceeded the schema's 20-character `coin_pair` column; this is preserved separately and not counted as a product-path result. The shortened fixture passed on the next focused run. No full suite/build was run.
- G32's candidate code boundary is addressed; whether duplicate LIVE OPEN rows are reachable in current operations is still unproven. Existing DYNAMIC duplicate-row policy is untouched. This remains an unaccepted offline candidate: product source, image, deploy, server, and operational DB remain unchanged. WS/REST live recovery, actual `lastSlCheckAt`, sell-failure follow-up, and DYNAMIC REAL/PAPER lifecycle still need the separate observer/verification inputs.

## Follow-up - refreshed main and review refs (2026-12-05 03:22 KST)

- Fetched `origin/main` and `origin/YamSaeng81/catwk-review-1204`. Main remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`; pinned CORE_PROMPT Git-blob SHA-256 remains `26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2`. The watched-defect `segments_checked_v2.py` Git-blob SHA-256 remains `fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879`.
- Latest Claude review is `2d47a41d445804b71698f6efb566c2ca6a6aafff`, reviewed core `6e448f75`, not the newer G32-candidate commits `e7518908`/`8ac41b93`. It leaves G32 open; the isolated candidate result at `8ac41b93` now addresses the LIVE duplicate-row path. No new main C1 raw predecessor/current observer evidence or C3 scan input appeared.
- Current branch is clean and upstream-matched at `8ac41b93179ed7c539ddfccd9819ac2c68cf02f5`. Only the focused offline H2 G32 test ran in the preceding code change (1/1, skip0, external attempts0); no full suite/build, production call, image, or deployment. C1/C3 remain dependent on missing source/observer inputs; C2's WS/REST runtime, actual check times, sell-failure follow-up and candidate acceptance remain external; C4's existing failed full run and 13-count discrepancy are unchanged.

## Follow-up - retain duplicate alarm with G32 list candidate (2026-12-05 03:24 KST)

- Static review of the isolated G32 list-query candidate found it would stop throwing on duplicate LIVE OPEN rows but also remove the prior exception-based signal. Kept the anomaly visible: the candidate now logs duplicate count and position IDs, then evaluates each row with the existing stop predicate. No threshold or exit rule changed.
- Regenerated the pinned-source candidate and rechecked patch application/hash reproduction. Focused offline H2 on the same-session duplicate fill passed 1/1, failures0/errors0/skips0, network guard installed, external attempts0. Latest XML SHA-256 `1db94c50642c986be1c950fe183b4fce33dcf349846a1458e505c93f932c7ea8`; patch SHA-256 `d1400ad7bfd83106efc2d28102a2db5d25c9d666e16eb40613a69bd5e6f3131c`; result and guard are in `c2/C2_G32_DUPLICATE_RESULT.json` and adjacent XML.
- This is still only a review candidate. The runtime reachability of duplicate LIVE rows and observer-owned WS/REST recovery, actual SL check timing and sell-failure follow-up are unverified. No product source, runtime, full suite, image, or deployment changed. C1/C3 remain input-blocked; C4 retains the recorded failed full run and unresolved 13-count discrepancy.

## Follow-up - Claude G33/G34 candidate review (2026-12-05 03:28 KST)

- Read latest independent review `793ca51f5b5511e7e96bad7ae8c6713111cdeef6`, which reviewed core `80478ac9`. It confirms G32 as a LIVE single-result lookup defect and raises G33 (unverified DYNAMIC parity) and G34 (multiple LIVE sell intents over duplicate rows).
- Static inspection of the pinned source confirms DYNAMIC intentionally selects `currentPositionId`, falling back to the oldest OPEN row, and logs duplicates; normal REAL/PAPER entry paths set the pointer to the new position. No source-backed counterexample to this selector was established. A legacy/non-atomic fill leaving a stale pointer remains unverified; no DYNAMIC all-row exit change is proposed.
- G34 is a real candidate behavior but its safe disposition depends on whether same-session duplicate rows represent additive separate exposures or overlapping accounting. The offline fixture does not establish that invariant. Selecting one row could leave an independently held tranche unchecked; exiting every row could over-submit if rows overlap. No speculative sell-policy change was made. Owner/runtime evidence is required before changing this anomaly policy.
- Added `c2/C2_G33_G34_REVIEW.md`. No tests/builds rerun; no product checkout or candidate patch changed. Current G21/G32 candidate remains unaccepted and unapplied; operational calls/image/deployment: 0. C2 still needs observer-owned WS/REST recovery, actual SL-check timestamps and sell-failure follow-up. C1/C3 remain input-blocked; C4 retains the failed full run and unresolved G13 count discrepancy.

## Follow-up - Claude review of G32 logging (2026-12-05 03:29 KST)

- Read review `e7a39887d68cf6ef621ed7a8e2ede097830b1b4c`, which reviews core `27446319`. It reports no new counterexample; it notes the duplicate-row error message can repeat on each accepted price-check tick (minimum five-second cadence) while the anomaly persists.
- Static review confirms the message is inside the duplicate-row handler after the per-coin throttle gate. This is a possible log-volume concern, not a stop-loss correctness failure. No rate-limit/suppression policy exists in the pinned candidate context, and changing the signal policy without a requirement is deferred. G33/G34 remain as previously classified; no tests/builds or product/candidate edits were made.
- Re-read current `ROOT_RESULT.md` (SHA-256 `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`); it remains the historical candidate summary and does not authorize operation. `origin/main` remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`; pinned instructions are unchanged.

## Follow-up - Claude G33 disposition (2026-12-05 03:34 KST)

- Read latest review `15ceab9d8dfc6609b49fdb7c47cb25a572f12c0d`, which reviewed core `c8f880db`. It confirms the pinned DYNAMIC realtime handler uses the list query plus `pickMonitoredPosition`; LIVE's duplicate-row single-result exception does not apply. G33 is resolved as not the same exception. A legacy fill leaving a stale DYNAMIC pointer remains unverified, so selection policy stays unchanged.
- Updated `c2/C2_G33_G34_REVIEW.md` to reflect G33's static resolution. G34 remains owner/evidence-dependent because duplicate-row quantity semantics determine whether per-row sell submissions are correct. No tests/builds or product/candidate code changes; operations/deployment: 0.


## Follow-up ? C2 G34 pending LIVE sell sibling (2026-12-05 04:11 KST)

- Read current G34 candidate review and preserved run artifacts. Reproduced a candidate defect in isolated H2: the exchange mock had one SELL order but two duplicate LIVE rows became CLOSING. Pinned `markClosingWithSellIntent` marks a position before preparing the intent, so rejecting a duplicate order can leave an orphan CLOSING row.
- Updated only the review candidate generator and probe: same LIVE session/coin serializes stop SELL intents while an active SELL exists; a sibling with no intent remains OPEN and retains its stop protection line. A fresh invalidation/recheck while the SELL is active confirms no extra order. Focused test passed 1/1, skip0, external attempts0; three permitted local DNS/JNDI probes. XML/guard/patch hashes and failed test iterations are recorded in `c2/C2_G34_DUPLICATE_SELL_RESULT.json`.
- Candidate patch SHA-256 `cd594aedff1ee4a598dcf150f4d5dee85f2f0805dea1212c84f59d15a427651f`; no product source, image, or deployment changed. G34 remains unresolved for acceptance: duplicate-row reachability and additive-vs-overlapping quantity semantics need owner/observer evidence. C1/C3 blockers and C4 failed full run/skip discrepancy unchanged; no operational calls.

## Follow-up ? C2 G34 active-state parity (2026-12-05 04:15 KST)

- Compared the candidate active SELL guard against the pinned engine's `ACTIVE_STATES`; caught and fixed the omission of `INTENT_READY`. Added an H2 regression with a ready SELL and OPEN sibling. G34 behavior test + ready-state test passed 2/2, skip0; external attempts0, local DNS/JNDI probes3. Exact hashes/result are in `c2/C2_G34_ACTIVE_INTENT_READY_RESULT.json`.
- Updated review candidate patch SHA-256 `f1b321a45d74fcc71e866f50ee0ab04bba600ab22f7f1cfd9128bac58fd326b3`. Candidate only, not accepted/applied; no product/image/deploy. G34 duplicate-row reachability/quantity semantics remain an owner/observer dependency.

## Follow-up - refreshed instructions and source refs (2026-12-05 04:18 KST)

- Fetched origin/main and re-read the current CORE_PROMPT.md; main remains c4bbc4981710b29ed07c96a22fbed626f85ba9a1. CORE_PROMPT Git-blob SHA-256 remains 26fdc56edd7f2d9f31f7ac2a8afc0fa33799692b5850318c7a8c25c7fc6a1dc2. The pinned C3 segments_checked_v2.py Git-blob SHA-256 remains fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879; no new watched-defect source appeared. No aggregate was regenerated.
- Latest Claude review ref remains 7018eb89, a docs-only review of fdac435f; it predates current G34 commits 07bd3135 and 09fb5234 and contains no newer candidate evidence.
- C1 exact predecessor bytes remain unavailable in preserved evidence; the fixture hash mismatch and separate observer-owned current-state requirement remain blockers. C3 still lacks event-link fields. C2 candidate remains review-only, with G34 H2 and INTENT_READY state coverage recorded; runtime duplicate-row reachability/quantity semantics and observer-owned WS/REST/actual SL timing/sell-failure data remain external. C4 existing failed full run and skip-count discrepancy are unchanged; no rerun was done.
- Current core HEAD at this check is 09fb5234088acc38e5727a65e9d0b6d664b46e53; no SSH, production DB, exchange, lease/session/order, deploy, cron, or Telegram call. Deployment remains 0.

## Follow-up - latest Claude G35/G36 review (2026-12-05)

- Fetched and inspected Claude review `f78502970906bfb71b538c728f11a7686c351451` of core `9962f2fc`. G34 remains a candidate fix only with quantity semantics/reachability unresolved. G35 is classified as a pre-existing fail-closed boundary: an unresolved active SELL such as UNKNOWN can block sibling exits for that session/coin; the candidate preserves sibling OPEN/protection state. No age-based clear/cancel/retry is safe to infer because an exchange-side order may still exist. G36 is a low-severity candidate query-cost issue (whole-session order history scanned per protection pass), not a correctness counterexample.
- Added exact read-only observation fields for G35 to `C2_READ_REQUEST.md`; this request remains prepared only and was not sent or executed. No C2 source/candidate logic changed.
- Re-read actual `maintenance-claim-candidate-20261204/ROOT_RESULT.md`; SHA-256 `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7` matches the historical manifest. No tests/builds rerun. Operations/image/deployment remain 0.

## Follow-up - refreshed preserved C3 source check (2026-12-05)

- Fetched `origin/main`; it remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`. Recomputed Git-byte SHA-256 for `docs/evidence/watched-defect-review-20261204/segments_checked_v2.py`: `fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879` (98,834 bytes), matching `C3_SOURCE_INDEX.json`. The pinned history and validation artifacts report preserved-byte checks and existing tests; no new scan source or event-link fields were found.
- No C3 aggregate or tests were regenerated. Existing segmentation remains the only supported result; missing event links/coverage stay as listed in `C3_GAPS.md`.
- C4 was not rerun: no finalized product-code change occurred; the prior full-run failure and 13 skip-count discrepancy remain unresolved. No tests/builds or operational calls in this follow-up.

## Follow-up - latest Claude review metadata (2026-12-05)

- Fetched and inspected Claude commit `b9b20aa93cbd9cd63d2431344c6c154a85259f31`; it only advances review metadata to core `0694af0c` and adds no new test or code finding. The previously audited G35/G36 classifications remain unchanged.
- Rechecked current plan §2 and the approved worker boundary: operational observer data is a separate batch responsibility; this worker did not issue runtime requests. C1 still lacks exact predecessor bytes and observer-owned state; C2's unresolved recovery/SL timing and G34 quantity semantics require those observer/owner inputs; C3 has no new scan source; C4 has no finalized product-code change to justify another full run.
- ROOT_RESULT SHA-256 remains `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`. No tests/builds repeated, no product changes, and deployment remains 0.

## Follow-up - Claude review of core 80886004 (2026-12-05 04:35 KST)

- Inspected review commit `901116f4f3d09da4ccac3f4453d7cd0e74423308`. It changes only `progress.json`, recording review of core `80886004` and the prior verified evidence inventory; it adds no test result, code change, or new counterexample. Its scope still lists real runner/lease/I/O wiring as unimplemented and A2-A4 as separate work.
- Therefore no candidate patch was made. C1 exact r9 predecessor/current observer evidence, C2 observer-owned runtime/recovery facts and owner decision, C3 new scan source, and C4 a finalized code candidate remain the same blockers. ROOT_RESULT remains pinned at SHA-256 `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`.
- No tests/builds or operational calls. No deployment. The worker tree was clean before this note.

## Follow-up - Claude review of core 6316159e (2026-12-05 04:40 KST)

- Inspected Claude review commit `54aa706b55d182c7f5e7e4c890a5a1ba4c25f08b`. It updates only review `progress.json` to record core `6316159e`; no code, tests, or new counterexamples were added.
- Re-read the prepared-only `C1_READ_REQUEST.md` and runner failure record. The later 12-04 snapshot narrows the chronology but still lacks the exact predecessor raw bytes matching pinned SHA `7cd34322…3df7`; the available fixture hash is `29021544…d5fb`. It also cannot establish present process/lease state. Keep C1 fail-closed and do not treat the historical snapshot as current.
- No runtime request, test/build rerun, product change, lease, image, or deployment. Current review still leaves real runner/lease/I/O wiring and A2-A4 outside completed scope.

## C2 G36 candidate follow-up (2026-12-05)

- Addressed Claude's G36 performance note in the review-only candidate. Replaced per-tick whole-session order materialization and stream filtering with the existing pinned session+coin+SELL+active-state `existsBySessionKindAndSessionIdAndCoinPairAndSideAndStateIn` repository method. Pinned repository blob `d269e51479eeaf8b97fb994513543651daaf9b64`; candidate patch SHA-256 `7f7aa63384e7f96e28ec8342a61855bffe9b3d06469b0949a3efba94dfe33229`. Previous patch/manifest/scratch marker are preserved as `new-position-cache-invalidation-pre-g36.patch`, `C2_NEW_POSITION_INVALIDATION_CANDIDATE_PRE_G36.json`, and `H2_INVALIDATION_SCRATCH_PRE_G36.json`.
- Fresh isolated scratch `C:\\Users\\SANGJO~1\\AppData\\Local\\Temp\\catwk-core-c2-invalidate-9rppiv0a`, extracted from the fixed source pin and patched without product-tree edits. Focused H2 G34 + INTENT_READY cases: 2 passed, 0 failures/errors/skips; network guard installed, external attempts blocked 0 (3 permitted local DNS/JNDI probes). XML SHA-256 `0e9dc18cc6b909ba948f600dc32ca32cd5dd93331bae48fba933f913a883e872`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`. Full test/build and query-plan/load measurement were not performed.
- G35 is unchanged and remains a fail-closed owner/observer dependency. Candidate remains unaccepted/unapplied; no image/deployment or operational call.

## C2 shared active-state candidate follow-up (2026-12-05)

- Audited Claude review `63f3f8bb6fd5b86034e4885d169766a787931224`: G36 query-scope issue resolved by the G36 candidate; review raised a low-risk duplicated-state-list concern. The pinned `OrderExecutionEngine.ACTIVE_STATES` is private, so the review candidate makes it package-scoped and passes the shared list to the same repository `exists` query. No state/threshold/predicate/order policy values changed.
- Generated a fresh candidate from the fixed `bf2514f5a6cf79196c5ad65de667baf5ebd27497` source pin. Focused H2 pending-SELL and INTENT_READY sibling cases passed 2/2, no failures/errors/skips; `NetworkIsolationGuard` installed, blocked external attempts0, local DNS/JNDI probes3. Patch SHA-256 `e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78`; XML SHA-256 `3a88cc9a5c6138f7f9249c4f12553ea9f9f48cb09b1835631a4986e70d4e4653`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`. Prior G36 patch/manifest/scratch marker are preserved as `*-pre-g37` artifacts.
- No full suite or query-plan/load measurement. No product change, observer request, operational call, image, or deployment. Candidate remains unaccepted; G34 semantics and G35 unresolved-Sell recovery remain owner/observer dependencies.

## Follow-up - Claude review of core 98872e2c (2026-12-05 05:05 KST)

- Inspected review commit `84a90bf4fadaeeea0e5adb9064fde2bae0ec6bbf`. It adds documentation of round 45 and advances review metadata only; it reports no new counterexample. It confirms the candidate's package-scoped shared `OrderExecutionEngine.ACTIVE_STATES` and existing focused H2 evidence; no Java test rerun was performed by the reviewer.
- G36 is resolved in the review-only candidate. G34 duplicate-row quantity/reachability and G35 unresolved SELL recovery remain owner/observer dependencies. C1 exact predecessor/current observation, C3 new scan source, and C4 finalized-code/full-validation conditions are unchanged.
- ROOT_RESULT SHA-256 remains `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`. No operational calls, product change, image, or deployment.

## Follow-up - C2 G35 active SELL state matrix (2026-12-05 05:24 KST)

- Re-read current checkpoint, pinned `ROOT_RESULT.md` and `ROOT_SHA256SUMS`; ROOT SHA-256 remains `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`. Current branch was `YamSaeng81/catwk-core-1204` at `f9d0a51075d9188bf8ea8e38ff395bdf3296ec20`, clean before this follow-up. Fetched `origin/main` at `c4bbc4981710b29ed07c96a22fbed626f85ba9a1` and Claude review at `84a90bf4fadaeeea0e5adb9064fde2bae0ec6bbf`; latest Claude commit is docs-only and adds no new finding.
- Reused the fixed `bf2514f5a6cf79196c5ad65de667baf5ebd27497` source archive and exact review-candidate patch SHA-256 `e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78`. Added `c2/run_g35_active_sell_matrix.py`, which verifies source and patch pins, then adds one isolated H2 matrix test across the six exact pinned `ACTIVE_STATES`. It verifies stop-hit sibling stays OPEN, no duplicate SELL is created, and the sibling protection line remains present for every state including `UNKNOWN`.
- Focused test passed 1/1 (failures/errors/skips 0); Gradle exit 0. Network guard installed, blocked external attempts 0, permitted local DNS/JNDI probes 3. XML SHA-256 `9b85bc80024e29feb9d50fdea36c568a565094ae881b32364fd592e41f5d01a`; guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`; build-log SHA-256 `267f0d81cb6280908edf9952efe6b7ce0a3ce4043e52d48c771e7cf702ab8d93`. Executed generator bytes are preserved as `c2/run_g35_active_sell_matrix-executed.py` (SHA-256 `88bf98b2e5f52d92e1ee6e9a59a4c3cb1a7d728c73a50f3f15b725ae39027b85`); the reusable generator now correctly parses the raw guard label and hashes to `dd37674a3958af000d112a1771ba84cb0b66b0fe7f423c7f19b660dbd179b1b2`. The first result summary's local-probe parser returned null; it was reconciled to the preserved guard file's `allowed_jndi_nameserver_probes=3`. This evidence correction and both generator hashes are in `c2/C2_G35_ACTIVE_SELL_MATRIX_RESULT.json`.
- First default `git apply --check` setup attempt failed before test execution due to zero-context patch hunks. The subsequent `--unidiff-zero` check/apply succeeded; both attempts are disclosed in the result. No test was reported from the failed setup.
- This is candidate-only fail-closed behavior, not UNKNOWN resolution/TTL/cancel/retry policy or production reachability. No product/operational source, runtime, image, or deployment changed; operational calls 0. C1 exact predecessor bytes/current observer state, C2 G34 reachability/quantity semantics and WS/REST/actual SL timing/runtime recovery, C3 new event-linked scan source, and C4 final-code full validation remain open. No full suite was repeated.

## Follow-up - Claude review round 46 (2026-12-05 05:30 KST)

- Inspected latest Claude commit `0f567cb01da9a480c7f108d7b4c3951841671209` reviewing core `9aad07d1`. It updates review README/progress only, confirms the G35 six-active-state matrix and generator hash accounting, and reports no new code counterexample. No Java test rerun.
- G35 remains open: consistent fail-closed blocking does not define a bound, alert, or recovery for a long-lived active SELL. No TTL, cancel, retry, or release policy added. C1 raw predecessor/current observer evidence, C2 runtime/owner inputs, C3 new event-linked scan input, and C4 finalized candidate/full validation remain unresolved. No operational calls, product change, image, or deployment.

## C2 DYNAMIC PAPER exposure lifecycle probe (2026-12-05 05:38 KST)

- Added a review-only runner `c2/run_dynamic_paper_exposure_lifecycle.py`. It extracts pinned `bf2514f5a6cf79196c5ad65de667baf5ebd27497` into a fresh temporary tree, applies the existing candidate patch SHA-256 `e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78`, and adds one H2 probe to the pinned `DynamicPaperTradingTest`.
- The probe seeds a same-coin stale protection-line cache and throttle marker, executes DYNAMIC PAPER `executeBuy` against synthetic candles, then confirms the committed position/current-position pointer and AFTER_COMMIT event invalidate both caches and advance line generation. Focused Gradle test passed 1/1, failures0/errors0/skips0; XML SHA-256 `05a80964b29f83cce288b925efadb1093a9c23b5c4fb0c4174558e31a14b16a7`; network guard installed, external attempts0, allowed local DNS/JNDI probes3 (guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`). Runner/result/build log/XML/guard are preserved under `c2/`; result JSON includes their hashes and failed setup iterations.
- Two attempts are disclosed: first failed before test compile because an import insertion marker did not exist; second reached H2 but used a 28-character coin key against the pinned 20-character column. The corrected isolated run passed. No pinned product source or current checkout product file changed. This verifies candidate event wiring for DYNAMIC PAPER only; DYNAMIC REAL fill lifecycle, runtime WS/REST recovery, actual `lastSlCheckAt` timing and sell-failure follow-up remain unverified. G34 quantity/reachability and G35 active-SELL bounded resolution remain owner/observer dependencies. No operations, image, deployment, or full suite/build.

## C2 DYNAMIC REAL positive-fill lifecycle probe (2026-12-05 05:41 KST)

- Added `c2/run_dynamic_real_fill_lifecycle.py`. On the same fixed source pin and review-only candidate patch, it exercises `OrderSettlementService.observeAndApplyBuyFill` for a DYNAMIC REAL order after a same-coin throttle/cache has been established. The isolated H2 probe confirms the positive fill commits, the new stop line is evaluated on the next price event, `lastSlCheckAt` advances, and the position enters the expected stop path (`CLOSING`).
- Focused test passed 1/1, failures0/errors0/skips0; XML SHA-256 `eaeba69b343fe5274790289fcc63719af21dceb6b84a3a55c9d32d0bcd2cc9f3`; network guard installed, blocked external attempts0, allowed local DNS/JNDI probes3 (guard SHA-256 `bde2c97ab66f0fc72519a9c138d8a748eebcb0d9c160159ab16fb3531df804ae`). Build log SHA-256 `75229c8663c8f3d85d83acf0ec213a8f2e78d7cbaec0540540c71a71dab93c78`. Runner/result/XML/guard/log are preserved under `c2/`.
- This is candidate-only isolated H2 evidence, not runtime proof or candidate acceptance. It fills the local DYNAMIC REAL positive-settlement event path gap alongside the preceding DYNAMIC PAPER test; WS/REST recovery, actual runtime SL timing, sell-failure follow-up and UNKNOWN age/recovery policy remain observer/owner-dependent. No product source, full suite, image, deployment, or operational call.

## C1 fixed-parent symlink probe (2026-12-05 05:44 KST)

- Reconfirmed from current checkpoint and commit `41ce5032` that `offline_gate.fixed_parent()` is already called by `prepare()` and `preflight()`. Existing targeted regressions reject relative/other-parent aliases and simulate Windows `FILE_ATTRIBUTE_REPARSE_POINT` (`0x400`) rejection; the historical 20/20 + 10/10 root run is not repeated.
- Added `c1/check_fixed_parent_symlink.py` to exercise the actual symlink path in a fresh temporary directory. This environment refused `Path.symlink_to` with Windows `WinError 1314` (client privilege required) before a link existed, so the probe records `status=blocked`; no elevated retry or privilege change was attempted. It does not count as a pass. Result records the exact error and the gate source SHA-256 `980a55ba3dbfc1448cbd6edd0a07f5b868e0d54c9a484751858958e93827f7ec`.
- The C1 local fixed-parent implementation is present, but this live filesystem variant remains unverified. More importantly, exact predecessor raw bytes pinned as `7cd34322…3df7` and a timestamp-consistent observer-owned process/lease/DB snapshot are still absent, so C1 remains fail-closed and no claim/lease/runner handoff is asserted.

## C4 - isolated full candidate validation with complete patch stack (2026-12-05 06:33 KST)

- Preserved the earlier single-patch full-run artifacts under `c2/*-single-patch-*`. That run used only cache-invalidation patch `e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78`; it failed three rollback-recovery probe cases. Read-only failure XML showed the cases were `liveFailedSellRollbackRetainsProtectionForFreshRecross`, `recoveredFailedSellMustRetainRecrossProtection`, and `partialFillRecoveryRebuildsStopCheckImmediately`.
- Read-only scratch compatibility check applied, in order, the three retained candidate patches to fixed source pin `bf2514f5a6cf79196c5ad65de667baf5ebd27497`; all `git apply --check` and apply steps succeeded. Patch hashes: cache invalidation `e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78`, LIVE rollback `38e338a77fc961a0d1f855676ce06ad053cd0b814935242ae33b19326df1755b`, DYNAMIC bounded rollback `08367f33cc1bdb393a9ee672e336a9a50962f02f7648f58de97915b02cb02119`.
- Re-ran the one isolated full candidate command against that exact three-patch stack: `gradlew.bat --offline :web-api:test :web-api:bootJar --no-daemon --rerun-tasks`. Exit 0; `bootJar` completed; Gradle HTML and aggregated XML agree: 1,644 tests, 0 failures, 0 errors, 140 ignored/skipped, 248 XML suites. The 140 skips are reported separately, never counted as passes. HTML SHA-256 `285ee880e4bd9a2b030956e7b5fd44f10c7e9c7c85e612fed401b1f2fcdf4f7d`; XML zip `9bea207c7da95f58bbc5ad51beb8963b77ef6ad0ac0edc45d540901b28e47347`; build log `f7c93a8c6a77e838615e6d887562c683b3a672b9ef660ced2f20c316c306d456`; NetworkIsolationGuard was installed, blocked external attempts 0, local DNS/JNDI probes 3 (guard SHA-256 `48e4bcf62d0bb16b0741c91ba0f22b9b3bdb27cda5350fea01cd50d82cd90283`). Full result JSON is `c2/C4_CANDIDATE_FULL_RESULT.json`.
- The failed single-patch Gradle console summary said 1,631 tests completed / 3 failed / 127 skipped while its report/XML had 1,644 / 3 / 140 (13-count discrepancy). The final successful stack run's HTML and XML agree at 1,644 / 0 / 140; the failed-run console discrepancy is retained explicitly as unreconciled in `c2/C4_CANDIDATE_FULL_SINGLE_PATCH_RESULT.json`, not presented as pass evidence.
- The failure was consistent with the earlier run omitting the two retained rollback patches; compatibility was established and the combined run is clean. This is candidate-only validation on an isolated historical pin, not product-tree, runtime, image, deployment, or operational proof. No SSH, production DB, exchange, lease/session/order, deployment, cron, or Telegram calls were made.
- C1 exact predecessor raw bytes/current observer snapshot remain unavailable; C2 candidate remains unaccepted and still needs observer/owner inputs for WS/REST recovery, actual SL check timing, sell-failure follow-up, duplicate-row reachability/quantity semantics, and bounded active-SELL alert/recovery; C3 still lacks event-linked scan source. No deployment or product-source changes.

## Follow-up - latest Claude junction probe (2026-12-05 06:34 KST)

- Inspected Claude commit `51e1fa77247b1a8fd1a58f35ca64430c20215d49`, which reviews core `e7398962`. Its independent Windows directory-junction probe succeeded without elevated permissions: reparse attribute `0x400` was set while `is_symlink` was false; `offline_gate.fixed_parent()` refused both the junction and a child path beneath it with `CLAIM_PARENT_REPARSE`, while the real-directory control was accepted. The first child-probe attempt hit `FileExistsError` from fixture setup and was preserved; a separated retry passed. This corroborates the reparse-point guard. It does not remove the earlier WinError 1314 limitation for an actual symbolic link, and it adds no C1 predecessor/current-state inputs. No new code change or repeated local probe.
- Refreshed pinned instructions from `origin/main`; HEAD remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`, with the same approved scope. No operational calls.
- C4 complete-stack candidate full validation is recorded at this checkpoint's preceding section. C1 exact predecessor and observer snapshot, C2 observer/owner data (WS/REST recovery, actual SL timing, sell-failure/active-SELL resolution, duplicate quantity semantics), and C3 event-linked scan inputs remain external dependencies; no product change or deployment.

## Follow-up - Claude full-stack review and C3 source pin (2026-12-05 06:36 KST)

- Fetched explicit remote-tracking refs for `main` and `YamSaeng81/catwk-review-1204` (read-only); `origin/main` remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`. Recomputed the raw Git-blob SHA-256 of `segments_checked_v2.py`: `fe6f7bdcb6489781795339b3ee8ccf6dc6fa6554a695ef86169d8eec59d50879` (98,834 bytes), matching `C3_SOURCE_INDEX.json`. No new scan source/event-link fields; C3 aggregate/tests were not rerun.
- Read latest Claude review `fcbdfa4dbb7ea9ff007a66b3f577958b35fcba6f` of core `3aceb763`. It independently verified the complete-stack run from preserved XML/zip and the 140 skipped count; it notes no new candidate counterexample. It also confirms the failed single-patch console/XML 13-count discrepancy remains unreconciled; the final successful run has HTML and XML agreement but no terminal test summary. Open review boundaries remain G11, G13, G21 (candidate not accepted), G31, G34 (owner semantics), and G35 (long-lived active SELL bound/alert/recovery).
- No repeated tests/builds, operational reads/calls, product changes, images, or deployment. C1 still needs exact predecessor bytes and observer-owned current process/lease/DB snapshot. C2's prepared-only `C2_READ_REQUEST.md` covers WS/REST and actual event/SL/SELL timelines; no runtime request was sent. G34/G35 require owner decisions/evidence. C4 complete-stack candidate full validation is now recorded; it does not accept or authorize the candidate.

## Resume check - unchanged sources (2026-12-05 06:56 KST)

- Rechecked own branch/worktree, ROOT_RESULT, `origin/main`, and latest Claude review. HEAD remains `4ed69db16f6d3d01fe4760db589948f5fbe40a75`; worktree was clean. Main remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`; Claude review remains `fcbdfa4dbb7ea9ff007a66b3f577958b35fcba6f`. ROOT_RESULT raw Git blob is 1,583 bytes with SHA-256 `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`.
- One PowerShell `Get-FileHash` attempt failed because `Get-FileHash` does not accept the text objects emitted by `git show` through that pipeline. No files or tests were affected; recomputed the digest directly from the Git blob and verified it against the pinned SHA. No tests/builds repeated and no operational access.
- No new C1 predecessor/current observer evidence, C2 observer/owner input, or C3 scan source appeared. C4 results remain in the preceding section. Outstanding implementation acceptance therefore remains dependent on those external inputs; no closeout or Monday handoff file created before its scheduled window.

## Resume check - current branch and pinned evidence (2026-12-05 13:33 KST)

- Verified this worktree is `YamSaeng81/catwk-core-1204` at `97f5282ad53cb3532ecae3110afab9886abd208e`, clean and tracking only its own origin branch. Refreshed `origin/main` and `origin/YamSaeng81/catwk-review-1204`; they remain `c4bbc4981710b29ed07c96a22fbed626f85ba9a1` and `fcbdfa4db7ea9ff007a66b3f577958b35fcba6f` respectively. No new review or main instruction commit appeared.
- Read the current plan's C1-C4 scope and the candidate `ROOT_RESULT.md` (stored under `maintenance-claim-candidate-20261204`, not the core evidence directory). Its raw file remains 1,583 bytes with SHA-256 `62e2c56e0480ddf3d62356a772bd507122e161ed79dd5c65ea93f96f8dc142e7`.
- The existing prepared-only `C1_READ_REQUEST.md`, `C2_READ_REQUEST.md`, and `C3_GAPS.md` remain the operative evidence boundaries. Exact C1 predecessor bytes and observer-owned current process/lease/DB snapshot are still absent; C2 WS/REST, actual SL timing, sell-failure and active-SELL owner/observer facts remain absent; C3 has no event-linked scan input. No request was sent and no operational access was made.
- C4's complete-stack isolated candidate result remains the preceding recorded result. No tests/builds were repeated, no product code or runtime artifacts changed, and deployment remains 0. No Monday handoff or weekend closeout file was created before its scheduled window.

## C1 local raw-byte search follow-up (2026-12-05 13:52 KST)

- Read-only inventory of evidence files named `*handover-consumed*` found one tracked fixture, `transition-r9-20261203/fixtures/handover-consumed-20261203-r1.from-read.json`, SHA-256 `29021544b969a37b3cdde8a8eed08d58a5d66fd38e24e77942dbe73a3c1ed5fb`; it does not match the transition-pinned `7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7`. No exact predecessor bytes were found in this named-file inventory, so the C1 chain stays fail-closed.
- A broader recursive hash scan of all evidence files did not complete within the 30-second command window and produced no result; it is not counted as a completed search. The focused filename/hash check did complete. No tests/builds or operational reads/calls were made; no files outside this checkpoint were changed.

## Independent review - C1 tracked evidence hash scan (2026-12-05 13:56 KST)

- Read Claude review commit `63c98081a42f413946f22ecf43378c18aec0750d` on `YamSaeng81/catwk-review-1204`. It reports a completed independent SHA-256 inventory of all 34,348 tracked blobs under `docs/evidence` at core tree `c28a45fb`, checking stored LF bytes and LF-to-CRLF form against the predecessor pin `7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7`; zero hits. This confirms no exact predecessor copy in tracked evidence at that tree, so C1 remains fail-closed.
- Review scope excludes untracked/working-tree-only material and other branches. No attempt was made here to scan other worktrees/branches or to synthesize the missing file. No new C1 runtime snapshot, C2 observer/owner input, or C3 event-linked scan source was provided. No tests/builds or operational calls; deployment remains 0.

## C1 complete current-tree tracked blob search (2026-12-05 16:57 KST)

- Completed a read-only scan of all unique tracked Git blobs at current core HEAD `4127a3a96fc0010e65a434ced6ff3bb98f10f688`; `git ls-files -s` enumerated 24,228 unique regular/symlink blobs and `git cat-file --batch` provided their exact stored bytes. SHA-256 target `7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7`: 0 matches. This completes the previously timed-out broad search for tracked content and covers paths outside `docs/evidence` as well.
- The checkout is clean and contained no untracked files at the start of this scan. The exact predecessor therefore remains absent from this worktree's tracked source; do not substitute or normalize the `29021544…` fixture. Untracked material appearing later, other worktrees, and server-owned current-state observations remain outside this scan.
- No tests/builds or operational access were performed. C1 remains fail-closed pending observer-owned exact bytes/current snapshot; C2 still awaits observer/owner data; C3 still awaits event-linked source. C4's existing isolated candidate result is unchanged; deployment remains 0.

## Resume check - unchanged refs and evidence (2026-12-05 18:06 KST)

- Verified the own worktree remains clean on `YamSaeng81/catwk-core-1204` at `a4eda8dc2e88f08ad92c87b1fcb026bd6fcd48ec`. Explicitly fetched only `origin/main` and `origin/YamSaeng81/catwk-review-1204`; they remain `c4bbc4981710b29ed07c96a22fbed626f85ba9a1` and `63c98081a42f413946f22ecf43378c18aec0750d`. No newer instruction or independent-review commit appeared.
- No new exact C1 predecessor bytes/current observer snapshot, C2 observer/owner event data, or C3 event-linked scan input was supplied. Existing fail-closed boundaries and C4 isolated validation result remain unchanged.
- No tests/builds or operational access were performed. No product/runtime changes, image, or deployment; deployment remains 0. External evidence/owner input remains required before advancing the blocked candidate work.

## Resume check — refreshed instructions and preserved runtime evidence (2026-12-06 08:01 KST)

- Confirmed the clean own worktree on `YamSaeng81/catwk-core-1204` at `62b1611524f4a25b5d2d0218426ac4360cc3e3de`. Fetched only `origin/main` and `origin/YamSaeng81/catwk-review-1204`; refs remain `c4bbc4981710b29ed07c96a22fbed626f85ba9a1` and `63c98081a42f413946f22ecf43378c18aec0750d`. The latest main prompt preserves the same operating restrictions and work order.
- Read Claude review `63c98081` and its C1 hash-scan disposition: 34,348 tracked evidence blobs at core tree `c28a45fb`, including LF/CRLF forms, had zero hits for the exact predecessor hash. This is a tracked-evidence result only; it does not establish absence from other branches/worktrees or untracked/server-owned bytes.
- Inspected the newest preserved runtime evidence on main, `docs/evidence/weekend-status-20261204-1852/`. Its observer sample is dated 2026-12-04 (latest-observer blob `38d060eae6e1a0b0739504340f3c863585e85eb6`; README blob `c7d36832720051e7df37044b86a986bc7faee021`) and therefore is historical, not a current Dec 6 process/lease/DB snapshot. It does not close C1's current-state gate or C2's requested WS/REST, actual SL, active-SELL/failed-sell timeline. No event-linked C3 scan input was added.
- No tests/builds or operational reads/calls were run. No product/runtime changes, image, or deployment; deployment remains 0. C1-C3 remain dependent on observer/owner evidence; C4's existing candidate validation is unchanged. Next: continue only with newly preserved evidence or prepare the scheduled Monday handoff during 07:30–08:00 KST.

## Monday handoff — 2026-12-07 07:31 KST

- Re-fetched only `origin/main` and `origin/YamSaeng81/catwk-review-1204`; latest refs are `c4bbc4981710b29ed07c96a22fbed626f85ba9a1` and `6c2b819176dd…`. Own branch was `6515051192d147a516f82a62fd24052440cf46b4`, clean before handoff docs. No newer evidence or review counterexample appeared.
- Created `MONDAY_HANDOFF.md` and `WEEKEND_DONE.json` because remaining C1–C3 work depends on separate observer/owner evidence and C4 requires later discrepancy resolution. Handoff records candidate SHA, test discrepancy/skip status, blockers, deployment 0, user decision boundary, and next read-only command. JSON parsed successfully; it does not authorize operational action.
- Handoff SHA-256: `eeedac5c7c71e8d927a137f12f70889e4405b580976923e767855c67cae2ee9b`; closeout JSON SHA-256: `8209cfca53b16514556f5805cfac150c89325d6afab203a3abbb03371fcb852e`.
- No tests/builds repeated, no product/runtime/image change, no external request sent, and no production action. Deployment remains 0. No development starts after 08:00 KST.


## Monday receipt clarification ? 2026-12-07 07:37 KST

- Resumed clean own branch at `1bf233e3697250fe506c613188b257d6640be7d0`; ROOT_RESULT read from maintenance-candidate directory after initial core-path file-not-found. Fetched main/review refs; main unchanged, latest Claude `7ab97a8cbb16c5a7099b1a2da9eaca292ff2c2af` is docs-only, no new counterexample.
- Corrected handoff C4 against existing final receipt: complete three-patch run exit0, HTML/XML 1644 tests/0 failures/0 errors/140 skips, compileJava executed and bootJar completed. Older missing-compose/UP-TO-DATE/count-discrepancy runs remain distinct historical evidence. No receipt regenerated.
- Closeout JSON initial parse rejected existing UTF-8 BOM; read with utf-8-sig and preserved all status fields while updating review metadata. JSON validation and diff check completed.
- No tests/builds repeated, product/runtime changes or operational calls; deployment0. External dependencies remain; see MONDAY_HANDOFF.
- Updated handoff SHA-256: `4c1a76e6f6092e4aea151042a61dfb70b96e7de4671adda941092737de76b7dc`; closeout SHA-256: `89fac9946ee07744ef16a36bd2111e13ac5a95c606daad49c3d8ab73a5fa5f37`.


## Resume review - 2026-12-07 07:40 KST

- Own HEAD `edf48e3774111697467e4b5ec1d907bc776ac6aa`, clean at entry. Read START_HERE, relevant plan closeout/night rules, checkpoint and maintenance-candidate ROOT_RESULT. Refreshed main/review refs; main remains `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`, with no CORE_PROMPT difference from local main.
- New Claude review `21da666318f58dbe1ed6d388891e861501f69437` confirms the corrected C4 handoff matches the preserved complete-stack receipt. It is docs-only and supplies no new counterexample or C1-C3 observer/owner evidence. Historical discrepancies and open review boundaries remain retained.
- Existing MONDAY_HANDOFF and external-evidence-required WEEKEND_DONE remain applicable. No code changes, repeated tests/builds, operational calls or deployment. Further candidate progress requires the already listed external evidence/decisions; no time-filling reruns.


## Resume check - 2026-12-07 07:45 KST

- Clean own branch at `57e90ed6e02aa15089c1a26d3a52dfa330f1bd9b`. Required entry documents and applicable closeout rules read. Refreshed main/review refs: unchanged `c4bbc498` / `21da6663`; CORE_PROMPT unchanged. No new source, counterexample or external evidence to advance C1-C3.
- Existing handoff/closeout and C4 receipt remain applicable. External-dependency wait; no repeated tests/builds, new development, operational calls or deployment. This check is not runtime monitoring.


## Resume check - 2026-12-07 07:50 KST

- Clean own HEAD `be1bd96c560fc067b06ab875655d00758f971b45`; required entry documents read. Main remains `c4bbc498`, CORE_PROMPT unchanged. New Claude review `69e448da078d00e5816790e4e123101254aed921` records docs-only core review; no new counterexample or C1-C3 external evidence.
- Existing Monday handoff and external-evidence-required closeout remain applicable. No tests/builds repeated, new development, operational calls or deployment. This local resume check is not runtime monitoring.


## Resume check - 2026-12-07 07:55 KST

- Clean own HEAD `520539dc7f22884435c61f75292275de39a5be64`; required entry documents read. Refreshed main/review unchanged at `c4bbc498` / `69e448da`; CORE_PROMPT unchanged. No new external evidence or counterexample.
- Added the latest local check to MONDAY_HANDOFF. Existing external-dependency closeout remains applicable. No repeated tests/builds, new development, runtime monitoring, operational calls or deployment. After 08:00 no new development under this authorization.
