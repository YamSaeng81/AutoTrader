# 12-03 Claude 제출 — 기대 실행 확인 대기 실패·감시기 연결·입력 경보 파일 경계 (검토 대기)

지시: [review-claude-night-20261203/CLAUDE.md](../review-claude-night-20261203/CLAUDE.md). **운영 접속·배포·설정·핀 적용·임대·세션 제어·주문 0.** 로컬 격리 PG 컨테이너 `exstop-pg-20261203`(127.0.0.1:15441, 새 DB `ex_d`)만 썼고 끝난 뒤 다시 정지했다(삭제하지 않음).

| 항목 | 결과 |
|---|---|
| 제품 후보 | **`b2da889cdabef3cc068e87b8db08f6eb3745f2dd`** = ee972e9d + 3353932b(503) + b2da889c(시험 1건). 가지 `candidate/expected-execution-stop-43e13c76`(push). [ee972e9d 대비 diff](candidate-diff-vs-ee972e9d.diff) |
| 감시 사본 | [adopt-r4/](adopt-r4/) (수용본 `review-adopt-r3-20261202/release-package`의 새 사본, 원본 미변경). **새 핀 `ed9e3632011473d18f837aff9c9e3a9006008b8bd9f06ce3a59b492bcf966dad`**, PRODUCT=b2da889c. 운영 핀 a1d5895c·등록은 바꾸지 않았다 |
| 시험 | PG 새 5/5 + 기존 PG 7/7 + H2 6/6(기존 5 + 새 1) · 감시 새 경계 21/21 + test_adopt 84/84 + 기존 87/87 · 변이 10/10 · 집계 파일 경계 7/7 |
| 반복 안 함 | 전체 회귀·jar·FE 빌드, 인접 H2 197건, 삭제 보호 PG 8건(바뀐 곳은 기대값 확인 경로뿐이고 시작 잠금 `lockExecution`은 그대로) |

## §1 PG 잠금 대기 실패 — 503 EXECUTION_CHECK_UNAVAILABLE

- **바꾼 곳은 기대값 있는 stop/emergency-stop의 확인 단계뿐이다**(`SessionExecutionGuard.requireExpectedExecution`). 잠금 대기·확인 읽기에서 `DataAccessException`·`PersistenceException`이 나면 새 예외 `ExecutionCheckUnavailableException`을 낸다. 이 예외는 `IllegalStateException` 계열이 아니어서 DYNAMIC 컨트롤러의 200+본문 변환에 걸리지 않는다. 공통 처리기는 **503 `EXECUTION_CHECK_UNAVAILABLE`** 고정 문구로 응답한다. SQL·잠금 원문은 서버 로그에만 남긴다.
- 일반 `Exception→500`, 시작 경로의 잠금 대기, 기대값 없는 수동 정지는 바꾸지 않았다.
- 제한 값은 구분해서 적는다. 운영 `application.yml`의 기본은 `DB_LOCK_TIMEOUT:10s`다. 기존 PG 시험은 20s, H2는 JVM 잠금 30s(`tryLock`)다. 새 시험의 **1s는 시험 시간용 값이고 운영값이 아니다.**
- H2의 30s 시간 초과는 `IllegalStateException` 그대로다(LIVE 409 CONFLICT, DYNAMIC 200 INVALID_REQUEST). 시험 기반 전용이라 503으로 바꾸지 않았다. 운영(PG) 경로와 다르다.

새 시험 `ExpectedExecutionCheckUnavailablePgTest`는 후보 가지에 있다(원문은 [diff](candidate-diff-vs-ee972e9d.diff) 안). 다른 JDBC 연결이 실제 `pg_advisory_xact_lock`을 쥔 상태에서 HTTP로 호출한다.

| 회차 | 결과 |
|---|---|
| [run1 빨간 단계](runs/run1-red-before-mapping.txt) — 503 대응 전(본체 변경만 stash) | 5건 중 3건 실패. 잠금 대기 거절은 **500 INTERNAL_ERROR**(약 1.05초)였다. [XML](runs/run1-red-TEST-ExpectedExecutionCheckUnavailablePgTest.xml) |
| [run2](runs/run2-green.txt) 대응 후 | **새 5/5**: LIVE·DYNAMIC × stop·emergency-stop 4건 모두 503, 1040~1546ms, 응답에 SQL·잠금 원문 없음. 세션·포지션·주문 행 불변, 거래소 대역 호출 0, 거절 쪽 잠금 미획득·대기 연결 0, 해제 뒤 권고 잠금 0. 같은 기대값은 해제 뒤 정지된다(영구 거절 아님). 다른 표의 같은 번호 잠금은 막지 않고, 기대값 없는 수동 정지는 기다리지 않는다(27ms). 앱 연결 `SHOW lock_timeout`=1s. 같은 묶음에서 기존 PG 7/7·H2 5/5 통과. [XML](runs/) |
| [run3 실패 보존](runs/run3-FAILED-h2-kst-raw-plus-mockmvc.txt) | 인코딩 없는 `+`가 400이라는 단언이 틀렸다. MockMvc는 서블릿의 `+`→공백 변환을 흉내 내지 않아 그대로 정지했다(합성 행). 그 단언은 지우고, 감시기 전송 형식(%2B)만 보도록 바꿨다 |
| [run4](runs/run4-h2-kst-form.txt) | H2 6/6. 새 1건: 등록 원문 `+09:00` 시각을 %2B로 인코딩해 보낸다. 1µs가 다르면 409이고 변경은 0, 같으면 비상정지된다. Java 17 `Instant.parse`는 오프셋 형식을 받는다 |

## §2 감시기 adopt-r4 — 기대 started_at 연결

변경 diff: [pair_monitor](runs/pair_monitor.py.diff) · [cont_monitor](runs/cont_monitor.py.diff) · [cont_runner](runs/cont_runner.py.diff) · [safe_api](runs/safe_api.py.diff) · [manifest](runs/policy-manifest.json.diff) · [등록 템플릿](runs/adopt-registration.TEMPLATE.json.diff) · [run-config 템플릿](runs/run-config.adopt.TEMPLATE.json.diff). 나머지 실행 파일 5개는 바이트가 같다.

- **값의 출처:** 러너가 등록의 `started_at_kst` 원문을 감시기 설정 `adopt_expected_started_at`으로 그대로 옮긴다. 감시기는 등록 epoch와 같은 시각인지 정수 연산으로 **검사만** 한다. armed ctx와 보조 감시를 거쳐 `ExecutionGuard.expected_started_at`으로 전달한다. epoch float에서 새 값을 만들지 않는다(`.5`는 `.5` 그대로 보낸다).
- **전송:** adopt의 자동 stop/emergency에만 `?expectedStartedAt=<원문, ':'→%3A, '+'→%2B>`를 붙인다. **POST 직전 DB 확인(기존 guard)은 그대로 먼저 한다.** 원문이 없거나 형식이 아니면 그 POST를 보내지 않고 `ADOPTED_EXECUTION_UNCONFIRMED` 보류로 끝난다. CANCEL·start/takeover는 guard가 없으므로 쿼리도 없다.
- **safe_api:** DYNAMIC94 stop·emergency-stop에 단일 키 `expectedStartedAt`와 등록 형식 값 하나만 연다. start의 쿼리, 다른 ID·LIVE, 추가 키, 인코딩 안 한 `+`, 소문자 인코딩, Z형, epoch, 7자리, 빈 값은 거절한다. 기대값 요청이 HTTP 오류로 끝날 때만 `ControlRejected(상태, 코드)`로 바꾼다(코드는 대문자 형식일 때만 꺼낸다). 기존 요청은 종전 그대로 `HTTPError`다.
- **PRODUCT = b2da889c:** 감시기는 서버 `git HEAD`가 PRODUCT와 같을 때만 돈다. 이 값을 바꿨으므로, 쿼리를 모르는 제품(43e13c76은 모르는 쿼리를 무시하고 그냥 정지한다)에는 기대값 요청을 보내지 않는다. **최종 배포 SHA가 b2da889c와 다르면 PRODUCT와 핀을 다시 고정해야 한다.**

## §3 대역 직접 경계 — [test_expected 21/21](runs/final-test_expected.log)

| 경계 | 결과 |
|---|---|
| 같은 실행 | stop·비상 모두 등록 원문 쿼리를 붙인다. 기존대로 stop 1회 + 비상 1회, 보류 없음. 각 POST 바로 앞에 DB 확인이 있다 |
| 다른 실행: 409 EXECUTION_CHANGED | 주감시·fallback·보조 감시·실제 반복 모두 **무임대 HOLD**(`SERVER_EXECUTION_CHANGED_AT_STOP:…`). 후속 POST 0, 비상 0, 보류 뒤 임대 갱신 0. 비상 단계의 409도 HOLD다 |
| 400(형식) / 503 EXECUTION_CHECK_UNAVAILABLE | **성공 아님**(성공 응답 미기록, 상태 RUNNING 유지). 재시도·비상 승격 0, HOLD |
| 다른 409(CONFLICT)·코드 없는 503 | 성공도 실행 변경도 아니다. 종전 경로를 따른다: 오류 기록(상태·코드), stop 재전송 0, 같은 실행 확인 뒤 비상 1회(기대값 포함) |
| 응답 불명(시간 초과) | stop 재요청 0. 서버가 이미 처리했으면 비상 0, 여전히 RUNNING이면 종전 정책대로 비상 1회(기대값 포함) |
| CANCEL / start·takeover | 쿼리 없음, 기존 동작 |
| 설정 | adopt인데 원문 없음, 1µs 차이, Z형, start에 원문이 있는 경우 모두 거절 |

- 기존 시험 수정은 대역의 경로 비교(쿼리 제거)와 설정 키 1개뿐이다. [test_cont](runs/test_cont.py.diff) · [test_admission](runs/test_admission.py.diff) · [test_adopt](runs/test_adopt.py.diff). 수정 전 사본으로 먼저 84/87 통과를 확인했다([r4-base-*](runs/)).
- [변이 10/10 CAUGHT](runs/mutation-check.txt) ([스크립트](runs/mutate_r4.py)): server_hold 무효, 쿼리 미부착, float 재생성, 허용 형식 완화, 409 전체를 실행 변경으로 처리, stop 직전 확인 제거, 원문 없는 guard 통과, 503을 종전 경로로 처리, 설정 일치 검사 제거, HTTP 오류 분류 제거.
- 실패 회차는 성공 수에 넣지 않았다. 그 로그는 덮어써져 보존되지 않았다.
  - 코드 변경 직후 대역 실패(test_adopt 15 실패, test_admission 6/10, test_cont 1/21): 설정 키·경로 비교 때문이었다.
  - 대역 수정 중 내 실수 2건: run-config에 키를 넣었고, 경로 비교가 하나 남았다.
  - test_expected 첫 회차 2건 실패: 내 단언 오류다(비상 단계에서 stop 성공 응답 파일 존재, DB 읽기 횟수 추정).

## §4 입력 원인 집계 r2 — [파일 경계 7/7](cause-check/check-r2.json)

r2(`63baf9b4…`)는 바꾸지 않았다. 새 서버 조회·봉 생성·허용 2칸 완화는 0이다. [스크립트](cause-check/check_cause_r2.py)

- 아침 N03의 5종(BLEND/WLFI/NIL/QTUM/ANIME)을 제품 로그 형식으로 넣었다. 한 원천이든 시점별로 나뉜 원천이든 **5개 대상이 각각 남고**, 상태는 모두 `OPEN(로그 시점)`이다.
- '판정 재개' 줄이 섞여도 회복으로 쓰지 않는다.
- 야간 표본의 tail 제한 UNKNOWN만 있으면 **미수집**이다. 앞 시점 OPEN 뒤에 UNKNOWN이 와도 OPEN이 지워지지 않는다.
- 보존된 N03 보고 원문(`43c5a3cd…`, 서버 해시와 일치)은 요약 형식이다. r2 정규식이 읽지 못해 **미수집**이 된다. BLEND 한 종으로 줄이지도, 0이나 회복으로 쓰지도 않는다. 보고 형식 어댑터는 없다.
- **관찰(결정점):** 12-02 r2 표의 입력 차단 칸은 07:36 원천 한 줄 때문에 `KRW-BLEND` 한 종만 보인다. JSON에는 `logged_at`과 `OPEN(로그 시점)`이 있지만 표에는 로그 시각·원천 범위가 없다. 그래서 표만 보면 전체 입력 상태로 읽힐 수 있다. 표 칸에 로그 시각과 '원천 로그 범위만'을 붙이는 최소 보완은 이번에 하지 않았다.

## 결정점 (총괄)

1. 503 대응 범위: PG 확인 경로만 바꾸고 H2 30s 시간 초과는 그대로 둔 것을 수용할지.
2. 응답 불명 뒤 비상 승격: '재요청 0'을 stop 재전송 0으로 해석했다. 비상 1회(기대값 포함)는 종전 정책대로 남겼다. 이것도 막을지.
3. 다른 409·코드 없는 503을 종전 경로(비상 1회 가능)로 둘지, HOLD로 바꿀지.
4. §4 표 보완 여부.
5. 제품 최종 후보가 고정되면 PRODUCT·핀을 재고정한다. 그 뒤 전체 회귀·jar·FE 빌드 1회를 한다. 운영 반영은 별도다.

이번 세션에서 계좌 한도 사용률이나 다른 사용률을 새로 확인하지 않았다(미확인). 체크섬은 [SHA256SUMS](SHA256SUMS)에 있고, 이 폴더는 `* -text`다.
