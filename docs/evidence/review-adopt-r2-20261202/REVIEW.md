# adopt-r2 / UI 43e13c76 총괄 검토

12-02 Codex. 제출 main 79f78796·1842d115, UI 43e13c76 검토. **F2·F3 및 UI 개발 수용, F1은 비상 정지 전환 경계 보완 필요. 감시 실행·핀 변경·운영 배포는 하지 않았다.**

## 확인한 결과

- 제출 SHA256SUMS 57/57 작업 파일 일치. 기존 adopt-r1과 총괄 반례를 수정하지 않았다.
- 총괄 Python 반례를 새 출력 경로에서 직접 실행해 **4/4 통과**했다. 실제 제어 조상·빈 임대 대상·실행 변경과 watchdog/cap stale 경계를 재확인했다. [실행](python-four.stderr.txt)
- 실제 UI TypeScript 함수를 실행해 모순 응답·중복·시계 후퇴를 현재 미확인으로 처리함을 확인했다. 정상 대조군 7개도 유지된다. 이 검사는 브라우저 화면 시험이 아니다. [출력](repro/ui-counterexamples-root-r2.json)
- **43e13c76 프런트 최종 `next build` 1회 rc0**. 컴파일·TypeScript·35페이지 생성 성공. backend 변경이 없어 PG·전체 회귀·jar는 반복하지 않았다. [빌드 기록](build-result.json)

## 남은 F1 — 보유 청산을 수반하는 비상 정지의 대상 실행

제출 README가 명시한 한계를 실제 `conclude → finish → pair_monitor.stop_once` 경로와 합성 IO로 재현했다. 첫 정지의 대상은 인수한 실행이다. 그 응답 후, 정지 확인을 기다리는 동안 사용자가 같은 세션을 새로 시작한 상황을 넣었다. 결과는 새 started_epoch에 **emergency-stop POST 1회**였다. 안전 단언은 실패했다. [재현](check.py) · [원문](escalation.log) · [POST/실행 기록](escalation-result.json)

이는 운영 사건이 아니다. 외부·서버 요청은 전혀 없었다. `wait_status`는 대역으로 RUNNING을 반환하고, 두 POST도 함수 대역에서만 기록했다. 첫 stop의 성공 뒤 새 실행이 RUNNING이 된 경우를 표현한 시험이다.

`current_execution_problem()`은 바깥 `conclude`와 watchdog 진입에서만 확인한다. 바이트 불변 `pair_monitor.stop_once`가 정지 확인 대기 뒤 비상 정지할 때는 실행을 다시 확인하지 않는다. `finish` 안의 추가 DB 읽기 뒤에도 자동 정지 요청 전 별도의 식별 검사가 없다. 실행 변경 시 무청산 보류 정책을 이 두 경계까지 전달해야 한다. 기존 원문을 바이트 불변으로 유지하는 조건은 **새 adopt-r3에서 필요한 최소 범위에 한해 해제**한다. 과거 원문·해시는 보존한다.

DB 확인과 HTTP POST 사이의 짧은 경합까지 원천 차단하려면 서버가 기대 started_epoch를 받아 잠금 안에서 비교해야 한다. 클라이언트 재검사는 이 원자성을 증명하지 못한다. 다음 제출은 수십 초 대기 뒤의 무검사 경계를 닫고, 남는 read/POST 경합은 별도로 정확히 적는다. 제품/API 변경은 이번 후속 범위가 아니다.

## 실제 운영 읽기

**12-02 14:56:39 KST** SSH 읽기 1회. [원문](status-1456.json)

- 기존 48f44109 배포의 backend f4ab5abf·frontend 43a1daa1/11:12 기동·재시작 0 유지.
- #203 RUNNING 주문 0·보유 0. #94 RUNNING 주문은 과거 2개·보유 0, 새 매수 없음.
- #94 임대 valid=false·갱신 없음. RUNNING은 신규 매수 허용과 다르며, 제품이 신규 매수를 차단한다.
- 누적 확정 15,456.93132836원, 보수적 사용 15,467.93210375원/50,000원, 미확정 0.
- 서버 읽기 관측 PID3799800 생존, 44표본·읽기 오류 0. 경보 표본 26은 무임대 RUNNING 알림이며 정상 0건으로 바꾸지 않는다.

설정·핀 변경·재기동·임대 부여·세션 제어·주문은 0회. 새 핀 3b5977e6는 아직 운영에 적용하지 않는다. 후속 원문이 바뀌므로 다시 계산한 최종 핀과 UI 배포 SHA를 함께 고정한 뒤 운영 반영을 검토한다. [Claude 후속](CLAUDE.md)
