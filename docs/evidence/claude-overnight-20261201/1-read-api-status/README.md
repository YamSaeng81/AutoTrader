# 1. 읽기 API 오류 응답 코드 보완 — 후보 `dea4d141` 제출 (검토 대기)

[야간 지시 §1](../../overnight-order-20261201/CLAUDE.md)에 따른 작업이다. 수용된 `46e78907` 위에 독립 브랜치 `candidate/read-api-status-46e78907`를 만들었다(origin 반영).

- `fae270f3`: 실패 시험만 추가
- `dea4d141`: 제품 보완

기점 대비 바뀐 파일은 2개다. 제품 파일 `GlobalExceptionHandler.java`(+38줄)와 시험 파일 1개다([diff](46e78907-to-dea4d141.diff)). 하지 않은 일: 운영 접속, 배포, 프런트 변경, 전체 회귀, jar·이미지 빌드.

## 원인 (코드 + 실제 MVC 요청으로 재현)

`GlobalExceptionHandler`에는 `ResponseStatusException`(RSE) 처리기가 없다. 경로·쿼리 형 변환 예외(`MethodArgumentTypeMismatchException`) 처리기도 없다. 그래서 두 예외 모두 `@ExceptionHandler(Exception.class) → 500 INTERNAL_ERROR`로 잡힌다. Spring은 가장 구체적인 처리기를 고르는데, 이 두 타입에는 `Exception`보다 구체적인 처리기가 없었다.

## 보완 (최소)

| 예외 | 종전 | 보완 뒤 |
|---|---|---|
| RSE | 500 | 선언한 상태 그대로. `code`=상태 이름, `message`=선언 사유(`getReason()`)만. 사유가 없으면 `요청을 처리할 수 없습니다.` |
| 경로·쿼리 형 변환 실패 | 500 | 400 `BAD_REQUEST`, `<파라미터 이름> 값의 형식이 올바르지 않습니다.` |
| 그 밖의 의도하지 않은 예외 | 500 고정 문구 | **변경 없음** |

- 응답 본문에 넣지 않는 것: RSE의 `getMessage()`(상태와 사유를 합친 형식), 원인 예외 원문, 스택, 예외 클래스 이름, 입력값. 원인 예외는 5xx일 때만 서버 로그에 스택과 함께 남긴다.
- 다른 처리기, 컨트롤러, DYNAMIC의 HTTP200/`success=false` 계약은 바꾸지 않았다. 주문 승인·예약·자본·거래소 호출·위험 한도·삭제 정책도 그대로다.

## 시험 — `ReadApiErrorStatusTest` (H2 전체 컨텍스트 + 실제 MockMvc 요청)

| 회차 | 코드 | 결과 | 원문 |
|---|---|---|---|
| r1 | 기점 46e78907 | 14건 중 실패 10. 그중 1건은 **시험기 결함**: `settings/upbit/order-chance`는 `market` 기본값이 있어 누락 대조가 성립하지 않았다(200) | [xml](runs/TEST-ReadApiErrorStatusTest-before-r1.xml) · [log](runs/gradle-before-r1-harness-defect.txt) |
| r2 | 기점 + 대조 요청 정정 (`backtest/available-coins` 필수 `timeframe`) | 14건 중 **제품 실패 9**, 대조 5 통과 | [xml](runs/TEST-ReadApiErrorStatusTest-before-r2.xml) · [log](runs/gradle-before-r2.txt) |
| 보완 뒤 | dea4d141 | **14/14** | [xml](runs/TEST-ReadApiErrorStatusTest-after.xml) · [log](runs/gradle-after.txt) |
| 관련 회귀 1회 | dea4d141 | 6클래스 **91/91** (새 시험 14, BacktestController 11, SessionOrderReadApi 7, DynamicSessionPaperVisibility 8, DeleteGuardFollowup 20, DeletionGuard 31) | [runs/related-after/](runs/related-after/) · [log](runs/gradle-related-after.txt) |

네 회차 모두 외부 연결 감시가 설치된 상태였고, 막힌 외부 시도는 0건이다(`NET-GUARD-summary*.txt`). r1의 `order-chance` 요청도 외부 시도 0건이었다. 보존한 XML은 판정 부분만 남기고 `system-out`/`system-err`를 `(stripped)`로 줄였다.

대표 요청별 결과(r2 → 보완 뒤):

| 영역 | 요청 | 기점 | 보완 뒤 |
|---|---|---|---|
| LIVE 읽기 | `GET /trading/orders/987654321` | 500 | 404 `NOT_FOUND`, 컨트롤러 사유 |
| LIVE 읽기 | `GET /trading/sessions/abc` | 500 | 400 (입력값 `abc` 미노출) |
| LIVE 읽기 대조 | `GET /trading/sessions/987654321` | 404 | 404 (불변) |
| DYNAMIC 읽기 | `GET /dynamic-sessions/abc`, `/abc/positions` | 500 | 400 |
| DYNAMIC 대조 | `GET /dynamic-sessions/987654321` | 200 `success=false NOT_FOUND` | **불변** |
| 모의 잘못된 ID | `GET /paper-trading/sessions/abc`, `/abc/positions`, `/1.5/orders`, `/1/orders?page=x` | 500 | 400 |
| 모의 대조 | `GET /paper-trading/sessions/987654321` | 400 (서비스 IllegalArgument) | 400 (불변) |
| 설정 | `POST /settings/db/reset` (비밀번호 미설정, 대상 BACKTEST) | 500 | 503 `SERVICE_UNAVAILABLE`. 삭제 경로 전에 멈춤 |
| 시험 전용 | 원인 예외가 붙은 RSE 404·502, 사유 없는 RSE 400 | 500 | 각각 404·502·400. 원인 원문 미노출 |
| 시험 전용 | 의도하지 않은 `RuntimeException` | 500 | 500 고정 문구 (불변) |

모든 오류 응답 본문에서 아래 표지가 하나도 나오지 않는지 확인했다: `Exception`, `at com.`, `FIXTURE-`, `eyJhbGci`, `upbit-raw`, `Failed to convert`, `NumberFormatException`, `For input string`.

## 바뀌는 다른 응답 (코드 근거, 따로 시험하지 않음)

- 백테스트 삭제·작업 조회 없음: 500 → 404. 작업 취소 충돌: 500 → 409.
- 텔레그램 시험 전송 실패: 500 → 502.
- DB 초기화 비밀번호 틀림: 500 → 401. 프런트 `settings/db-reset/page.tsx:106`은 401이면 `비밀번호가 올바르지 않습니다.`를 보인다. 종전에는 이 분기에 닿지 못했다. 503은 프런트에서 종전처럼 `서버 오류가 발생했습니다.`로 보인다.
- 프런트 axios 계열은 4xx와 5xx를 똑같이 실패로 처리한다. 상태 코드를 직접 비교하는 곳은 위 db-reset 한 곳뿐이다(`grep response?.status`).

## 남은 것

- 남은 500 경로(이번 범위 밖, 시험하지 않음): 없는 경로(`NoResourceFoundException`), 405, 깨진 JSON 본문(`HttpMessageNotReadableException`)도 같은 `Exception` 처리기에 잡혀 500이 될 것으로 코드상 보인다. 처리하려면 같은 방식으로 별도 후보가 필요하다.
- 낡은 주석: `PaperTradingController.java:435`의 "RSE는 전역 처리기에서 500이 되므로 쓰지 않는다"는 이 후보가 반영되면 사실과 맞지 않는다. 동작에는 영향이 없어 이번에는 고치지 않았다.
- RSE 사유는 응답에 그대로 나간다. 현재 사유는 모두 코드가 선언한 문구다. 백테스트의 404 사유는 서비스 `IllegalArgumentException` 문구를 옮긴 것인데, 이 문구는 종전에도 같은 전역 처리기의 `IllegalArgumentException` 경로로 응답에 나가던 종류다. 앞으로 거래소 원문을 사유에 넣지 않는다는 규칙은 계속 지켜야 한다.
- 다음 단계: 검토 수용 뒤 통합 전체 회귀에 포함한다. 운영 반영은 별도 승인을 받는다.
