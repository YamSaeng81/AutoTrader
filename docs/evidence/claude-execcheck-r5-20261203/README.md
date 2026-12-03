# 12-03 Claude 제출 — adopt-r5: 기대값 있는 제어의 모든 409·503 보류, 집계 표 원천 범위 표시 (검토 대기)

지시: [review-execcheck-20261203/CLAUDE.md](../review-execcheck-20261203/CLAUDE.md). **서버 접속·주문·배포·핀 적용·임대·세션 제어는 하지 않았다.** 실행 중인 r3 감시(a1d5895c)·등록·운영 원문은 읽지도 바꾸지도 않았다. r4 제출 폴더([claude-execcheck-20261203](../claude-execcheck-20261203/README.md))와 집계기 r2 원본은 바이트 그대로 두었다.

| 항목 | 결과 |
|---|---|
| 제품 | **`b2da889cdabef3cc068e87b8db08f6eb3745f2dd` 유지.** Java·FE 변경은 0이다 |
| 감시 사본 | [adopt-r5/](adopt-r5/)는 adopt-r4를 복사한 새 사본이다(복사 직후 r4 체크섬 20/20 일치, [목록](runs/r4-copy.sha256)). 바뀐 실행 파일은 `pair_monitor.py`(`server_hold`만)와 `cont_monitor.py`(주석만)다. **새 핀 `31ad2cab1e12da0339a39d74388974cb075c588fe93b4e20cc2c7e81296e33f6`**(ed9e3632 대체), PRODUCT=b2da889c |
| 시험 | 감시 직접 경계 [test_expected 27/27](runs/final-test_expected.log). 빨간 단계: 같은 시험을 r4 원본에 돌리면 [13건 FAIL](runs/red-r5-tests-on-r4-sources.log)(새 HOLD 12 하위 시험 + 분류 1), 대조군은 r4에서도 통과. [manifest 대조](runs/manifest-check.json). 집계 [test_cause 22/22](runs/test_cause-r3.log)·[표 범위 C1~C9 9/9](cause-check/check-r3.json) |
| 반복 안 함 | PG·H2·인접 197·삭제 보호 8·전체 회귀·jar·FE 빌드. test_adopt 84·기존 87은 다시 돌리지 않았다. 바뀐 분기는 `ControlRejected`에서만 갈리고, 이 예외는 기대값 쿼리가 붙은 요청에서만 생긴다. 그 대역은 test_expected만 쓴다(`grep`: test_cont에는 대역 정의만 있다) |

## §1 409·503은 코드와 관계없이 HOLD — [pair_monitor diff](runs/pair_monitor.py.diff)

`server_hold`(기대값 있는 stop·emergency-stop 요청의 서버 거절 분류)만 바꿨다.

| 서버 응답 | r4 | r5 |
|---|---|---|
| 409 `EXECUTION_CHANGED` | HOLD `SERVER_EXECUTION_CHANGED` | 같음 |
| 409 다른 코드·코드 없음·손상 본문 | 종전 경로(같은 실행이면 비상 1회) | **HOLD `SERVER_CONFLICT_UNCONFIRMED`** |
| 503 `EXECUTION_CHECK_UNAVAILABLE` | HOLD `SERVER_EXECUTION_CHECK_UNAVAILABLE` | 같음 |
| 503 코드 없음·다른 코드 | 종전 경로 | **HOLD `SERVER_UNAVAILABLE_UNCONFIRMED`** |
| 400 | HOLD | 같음 |
| 500·502 등, 응답 불명 | 종전 경로 | 같음(§2) |

- 새 사유 두 개도 기존 `ServerControlHold`로 올라간다. 그래서 주감시·fallback·보조 감시가 같은 무임대 보류(`HOLD_NO_LEASE:…`, 갱신 중단)로 끝나고 그 뒤 POST는 0이다. `cont_monitor` 동작 코드는 바꾸지 않았다.
- 원래 HTTP 상태와 코드(대문자 형식일 때만)는 `stop-error.json`/`emergency-stop-error.json`에 남는다. 미확인 사유는 hold 사유로 남는다. 서버 본문의 message는 남기지 않는다. 시험에서는 SQL 문구를 본문에 넣고 실제 `safe_api._rejected`를 거치게 했고, 출력 폴더·차단 표지 어디에도 그 문구가 없음을 확인했다.

| 직접 경계(새 `OtherConflictUnavailableHold` 5개, 하위 시험 12) | 결과 |
|---|---|
| stop 단계 × 409 CONFLICT / 409 코드 없음 / 503 코드 없음 / 503 다른 코드 | `[STOP_Q]` 1회 뒤 POST 0, 비상 0. 상태 RUNNING 유지(성공으로 세지 않음). 상태·코드 보존, 사유에 EXECUTION_CHANGED 없음, 본문 원문 0 |
| 비상 단계 × 409 / 503 | `[STOP_Q, EMERG_Q]`에서 멈추고 `…_AT_EMERGENCY_STOP` HOLD |
| fallback × 409 코드 없음 / 503 | 원래 OSError는 그대로 올리고, 정지 대신 HOLD |
| 보조 감시 × 409 / 503 | `HELD`. `watchdog-held.json`만 남고 `watchdog-fired.json`은 없음 |
| 실제 반복 × 409 / 503 | 보류 뒤 임대 갱신 POST 0 |

기존 시험 두 개(`test_other_409_not_success_not_execution_change`, `test_503_without_check_code_is_existing_path`)는 r5에서 뺐다. 이 두 시험의 옛 기대값(비상 1회)은 [r4 원문](../claude-execcheck-20261203/adopt-r4/test_expected.py)과 [r4 결과 로그](../claude-execcheck-20261203/runs/final-test_expected.log)에 남아 있다. 분류 시험의 옛 기대값(다른 409·503 → None)은 새 기대값으로 바꿨다. 전체 변경은 [test_expected diff](runs/test_expected.py.diff)에 있다.

## §2 응답 불명 정책 유지 — 대조군 `UnknownResponseControl` 5개

| 경우 | 결과 |
|---|---|
| 응답 불명, 서버는 이미 처리(종료) | `[STOP_Q]`만, 추가 0, HOLD 없음 |
| 응답 불명, 같은 실행이 여전히 RUNNING | stop 재전송 0, 기대값을 붙인 비상 1회 |
| 응답 불명 뒤 새 실행 | 비상 전 HOLD `ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP`, `sent-emergency-stop` 없음 |
| 응답 불명 뒤 DB 읽기 불가 | 비상 전 HOLD `ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_EMERGENCY_STOP` |
| 500 INTERNAL_ERROR(409·503 아님) | r4와 같은 종전 경로(재전송 0, 비상 1회) |

전송 결과를 모르는 경우(시간 초과)와 서버가 안전하게 거절한 경우(409·503)는 서로 다른 분기다. 앞의 것은 `ControlRejected`가 아니어서 `server_hold`가 None을 돌려준다. CANCEL·start/takeover 경로와 쿼리 없는 기존 요청은 바꾸지 않았다(`WireForm` 4개 그대로 통과).

## §3 집계 표의 원천 범위 — [cause-r3/](cause-r3/) · [diff](runs/cause_summary.py.diff)

r2 사본에서 바꾼 것은 입력 차단 항목의 원천 정보와 표 칸뿐이다. 원천 목록 두 개는 바이트 그대로 복사했다(C9). 새 어댑터는 없다.

- 항목마다 `source = {file, point_at(원천 관측 시점), line/lines_in_source, log_range}`와 원래 `logged_at`을 붙였다. 표 칸 끝에는 **'이 원천에서 확인된 대상만'**을 단다.
- 줄 첫머리가 ISO UTC 시각이 아니면 `logged_at = 미수집`이다. 원천 파일이나 관측 시점이 주어지지 않아도 각각 `미수집`이다. 로그 조회 범위(tail·since)는 지금 보존된 candle-alert 원천에 없으므로 `미수집`으로 둔다. 추정하지 않는다.
- 새 출력: [summary-20261202.md](cause-r3-out/summary-20261202.md) / [.json](cause-r3-out/summary-20261202.json). 12-02 행의 입력 차단 칸은 다음과 같다. `KRW-BLEND:H1 INPUT_BLOCK_COIN_EXCLUDED(결측3/허용2) 로그 2026-12-02T07:33:26.160421063Z · 원천 ui-adopt-rollout-20261202/candle-alert-073624932379Z.json 줄1/1(관측 2026-12-02T07:36:24.790277+00:00) · 로그 범위 미수집 — 이 원천에서 확인된 대상만`

| 확인 | 결과 |
|---|---|
| C1 한 원천·5종 | 5개가 따로 나온다. 같은 파일, 줄 1~5/5, 각자의 로그 시각. 범위 표시는 칸 끝에 1회 |
| C2 5개 원천 | 각 항목이 자기 파일·관측 시점·줄1/1을 유지한다 |
| C3 '판정 재개' 줄 | 회복으로 쓰지 않는다(OPEN 유지) |
| C4 tail UNKNOWN 표본만 | 표 칸이 `미수집`이다(0·회복 아님, 범위 문구도 없음) |
| C5 뒤 시점 줄 없음 | 앞 항목이 자기 원천과 함께 남는다 |
| C6 N03 보고 원문(`43c5a3cd…`) | 읽지 못해 `미수집`이다. BLEND 한 종이나 0으로 바꾸지 않는다 |
| C7 시각·원천 미제공 | 각각 `미수집`. 날짜 없는 첫 토큰을 시각으로 쓰지 않는다 |
| C8 실제 12-02 원천(build 경유) | 위 칸 그대로 나온다. 나머지 4종은 이 원천에 없어서 표에 없다 |
| C9 원본 보존 | r2 `cause_summary.py`(63baf9b4)·기존 summary JSON/MD·원천 목록 해시가 claude-night SHA256SUMS와 같다 |

## §4 고정 값

- 제품 `b2da889cdabef3cc068e87b8db08f6eb3745f2dd`(PRODUCT·manifest·등록 템플릿 모두 같음).
- manifest는 `cont_runner.policy_manifest`로 다시 만들었다. r4와 다른 곳은 소스 해시 2개뿐이다([diff](runs/policy-manifest.json.diff)). 표준 직렬화와 같고, 9개 소스 해시가 실제 파일과 맞는다.
- **핀 `31ad2cab1e12da0339a39d74388974cb075c588fe93b4e20cc2c7e81296e33f6`**. 빈 run-config 템플릿의 `review_pin`만 바꿨다([diff](runs/run-config.adopt.TEMPLATE.json.diff)). 등록 템플릿은 바꾸지 않았다.
- adopt-r5를 쓰려면 b2da889c 배포와 이 핀 적용이 먼저 있어야 한다. 최종 backend 전체 검증·LF jar·운영 반영은 총괄 몫이다. FE는 바뀌지 않았으므로 43e13c76의 build·인수 근거를 그대로 쓴다.

## 별도 후순위(설계 메모만, 구현 0)

CLI 러너는 인수에 성공한 뒤 감시 종료를 기다리며 무기한 멈춰 있다. 그래서 사용자가 Ctrl+C로 러너만 끝낸 혼동이 있었다. 다음 별도 설계의 최소안은 이렇다. OBSERVING이 확정되면 러너가 한 번만 출력한다: 주감시·보조 감시 자식 PID, 각 로그·heartbeat 경로, "이 창은 대기만 한다. Ctrl+C는 러너만 끝내고 감시는 계속된다"는 설명. 명시 중단 방법 안내 문구는 그 설계 때 실제 절차에서 옮긴다. 출력만 더하고 제어 흐름은 바꾸지 않는다. 지금 실행 중인 파일은 편집하지 않았고 서비스도 재시작하지 않았다.

체크섬은 [SHA256SUMS](SHA256SUMS)에 있다. 이 폴더는 `* -text`다.
